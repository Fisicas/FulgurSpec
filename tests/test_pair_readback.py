import json
from pathlib import Path

import h5py
import numpy as np
import pytest

from fulgurspec.acquire import main as acquire
from fulgurspec.pair import extract, verify_pair


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def independent_runs(tmp_path):
    # Only the Maya can trigger, so the USB cutout must come from scratch.
    suppress = tmp_path / "quiet.json"
    suppress.write_text(
        json.dumps(dict(oxygen_sigma=1e6, pair_sigma=1e6, broadband_sigma=1e6))
    )
    runs = []
    for name in ("maya", "usb650"):
        run = tmp_path / name
        args = [
            "--backend",
            "replay",
            "--replay-file",
            str(EXAMPLES / (name + "_event50.npz")),
            "--spool",
            "--output",
            str(run),
        ]
        if name == "usb650":
            args += ["--settings", str(suppress)]
        assert acquire(args) == 0
        runs.append(run)
    return tuple(runs)


def test_saved_cutout_readback_and_clock_offset(independent_runs, tmp_path):
    a, b = independent_runs
    out = tmp_path / "result.h5"
    extract(a, b, out, offsets_ms=(0, 50), tolerance_s=0.2)
    assert verify_pair(a, b, out) == 1
    with h5py.File(out, "r+") as f:
        assert f.attrs["source_verified"]
        window = f["window_000001"]
        partner = window["B"]
        assert partner.attrs["clock_correction_added_ns"] == 50_000_000
        timing = partner["background_frame_index"][:]
        assert (
            timing["utc_ns"] + 50_000_000 < window.attrs["start_utc_ns"] - 200_000_000
        ).all()
        with np.load(EXAMPLES / "usb650_event50.npz") as src:
            np.testing.assert_array_equal(
                partner["background_raw_counts"][:], src["counts"][timing["seq"]]
            )
        partner["raw_counts"][3, 80] += 1
    with pytest.raises(ValueError, match="Verification failed.*raw_counts"):
        verify_pair(a, b, out)


def test_context_independent_background(independent_runs, tmp_path):
    a, b = independent_runs
    short = tmp_path / "short.h5"
    wide = tmp_path / "wide.h5"
    extract(a, b, short, context_s=0.1)
    extract(a, b, wide, context_s=1.5)
    with h5py.File(short) as fs, h5py.File(wide) as fw:
        for label in ("A", "B"):
            index = f"window_000001/{label}/background_frame_index"
            np.testing.assert_array_equal(fs[index][:], fw[index][:])


def test_no_partner_coverage_is_explicit(independent_runs, tmp_path):
    a, b = independent_runs
    out = tmp_path / "missing.h5"
    with pytest.warns(UserWarning, match="no frame overlaps the nominal pulse"):
        extract(a, b, out, tolerance_s=0.1, context_s=0.1, offsets_ms=(0, 100_000))
    with h5py.File(out) as f:
        station = f["window_000001/B"]
        assert station.attrs["nominal_pulse_frame_count"] == 0
        assert station.attrs["status"] == "no overlapping frames"
        assert "raw_counts" not in station and f.attrs["source_verified"]


def test_gap_records_raw_without_cross_gap_subtraction(independent_runs, tmp_path):
    a, b = independent_runs
    event = next((a / "events").glob("*.h5"))
    with h5py.File(event) as f:
        when = int(f["pulses"][0]["peak_utc_ns"])
    with h5py.File(b / "session.h5", "r+") as f:
        table = f["frames"]
        ix = np.argmin(abs(table["utc_ns"] - when))
        row = table[ix]
        row["gap_before"] = True
        table[ix] = row
    out = tmp_path / "gap.h5"
    with pytest.warns(UserWarning, match="gap"):
        extract(a, b, out, tolerance_s=0.1, context_s=0.4)
    with h5py.File(out) as f:
        partner = f["window_000001/B"]
        assert "raw_counts" in partner and "background_raw_counts" in partner
        assert "excess_counts" not in partner


def test_refuse_partial_or_mismatched_source(independent_runs, tmp_path):
    a, b = independent_runs
    unfinished = b / "events" / "event_002200.h5.partial"
    unfinished.touch()
    with pytest.raises(ValueError, match="Unfinalized"):
        extract(a, b, tmp_path / "incomplete.h5")
    unfinished.unlink()
    with h5py.File(b / "scratch.h5", "r+") as f:
        f["valid_mask"][12] = not f["valid_mask"][12]
    with pytest.raises(ValueError, match="mask"):
        extract(a, b, tmp_path / "mismatched.h5")


def test_compact_archive_union(independent_runs, tmp_path):
    from fulgurspec.archive import create_archive
    from zipfile import ZipFile

    a, b = independent_runs
    result = tmp_path / "compact.zip"
    info = create_archive(a, b, result)
    assert info["windows"] == 1 and (b / "scratch.h5").exists()
    with ZipFile(result) as z:
        assert not any(name.endswith("scratch.h5") for name in z.namelist())
        assert "A/session.h5" in z.namelist() and "B/session.h5" in z.namelist()
        with h5py.File(z.extract("whole_night_features.h5", tmp_path)) as summaries:
            with h5py.File(b / "session.h5") as src:
                assert summaries["B/features"].shape == (len(src["frames"]), 11)
        assert verify_pair(a, b, z.extract("paired.h5", tmp_path)) == 1
    with pytest.raises(FileExistsError):
        create_archive(a, b, result)


def test_queued_pair_waits_for_both_and_releases_only_after_verification(
    independent_runs, tmp_path, monkeypatch
):
    from fulgurspec import finish_pair
    from zipfile import ZipFile

    a, b = independent_runs
    output = tmp_path / "queued.zip"
    phases = {a: "recording", b: "recording"}
    monkeypatch.setattr(finish_pair, "state", lambda r: phases[r])

    def stopped_in_sequence(_):
        assert not output.exists() and all((r / "scratch.h5").exists() for r in (a, b))
        phases[a if phases[a] == "recording" else b] = "stopped"

    monkeypatch.setattr(finish_pair.time, "sleep", stopped_in_sequence)
    assert "released both" in finish_pair.finish(a, b, output, release=True)
    assert not (a / "scratch.h5").exists() and not (b / "scratch.h5").exists()
    with ZipFile(output) as z:
        assert z.testzip() is None
        with h5py.File(z.extract("paired.h5", tmp_path)) as pair:
            assert (
                pair.attrs["source_verified"]
                and "raw_counts" in pair["window_000001/B"]
            )


def test_queue_preserves_preexisting_scratch_and_archive_failure(
    independent_runs, tmp_path, monkeypatch
):
    from fulgurspec import finish_pair

    a, b = independent_runs
    for r in (a, b):
        with h5py.File(r / "scratch.h5") as h:
            assert h["counts"].compression == "gzip" and h["counts"].fletcher32
    with pytest.raises(ValueError, match="while both"):
        finish_pair.finish(a, b, tmp_path / "old.zip", release=True)
    phases = iter(["recording", "recording", "stopped", "stopped"])
    monkeypatch.setattr(finish_pair, "state", lambda r: next(phases))

    def disk_error(*args):
        raise OSError("full")

    monkeypatch.setattr(finish_pair, "create_archive", disk_error)
    with pytest.raises(OSError, match="full"):
        finish_pair.finish(a, b, tmp_path / "failed.zip", release=True)
    assert all((r / "scratch.h5").exists() for r in (a, b))


def test_queue_keeps_warning_windows(independent_runs, tmp_path, monkeypatch):
    from fulgurspec import finish_pair

    a, b = independent_runs
    phases = iter(["recording", "recording", "stopped", "stopped"])
    monkeypatch.setattr(finish_pair, "state", lambda r: next(phases))
    monkeypatch.setattr(
        finish_pair,
        "create_archive",
        lambda *args: {"windows": 1, "station_windows_with_warnings": 1},
    )
    assert "retained" in finish_pair.finish(a, b, tmp_path / "test.zip", release=True)
    assert all((r / "scratch.h5").is_file() for r in (a, b))
