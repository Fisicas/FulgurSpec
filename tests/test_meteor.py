"""Meteor candidates are timing windows, not a physical classification."""

import json
from pathlib import Path
from unittest.mock import patch

import h5py
import numpy as np
import pytest

from fulgurspec import acquire
from fulgurspec.archive import _summarize
from fulgurspec.detector import Detector, Settings, Frame, LINES_NM, METALS
from fulgurspec.gui import start_worker
from fulgurspec.storage import Recorder
from fulgurspec.pair import read_pulses


def example(name):
    with np.load(Path(__file__).parents[1] / "examples" / f"{name}_event50.npz") as f:
        return f["wavelength_nm"], f["valid_mask"]


def line(x, centers):
    y = sum(np.exp(-4 * np.log(2) * ((x - c) / 1.8) ** 2) for c in centers)
    return y / y.max()


def scan(i, y):
    return Frame(i, i * 100000000, i * 100000000, 100000, y)


@pytest.mark.parametrize("station", ["maya", "usb650"])
@pytest.mark.parametrize("index", [0, 1])
def test_metal_alone(station, index):
    x, good = example(station)
    for mode in ("meteor", "lightning"):
        det = Detector(x, good, Settings.preset(mode), 4095)
        y = np.full_like(x, 120.0)
        for i in range(50):
            assert not det.evaluate(scan(i, y), False).triggered
        bad = y.copy()
        bad[np.argmin(abs(x - METALS[index][1][0]))] += 1000
        assert not det.evaluate(scan(50, bad), False).triggered
        result = det.evaluate(scan(51, y + 80 * line(x, METALS[index][1])), False)
        assert result.triggered == (mode == "meteor")
        if result.triggered:
            assert result.reason == "met_" + METALS[index][0] + "_1"


@pytest.mark.parametrize("n", [2, 4, 8, 16])
def test_integrated_bg_and_persistence(tmp_path, n):
    x, good = example("maya")
    y = np.full_like(x, 120.0)
    with Recorder(
        tmp_path / "run", x, {}, Settings.preset("meteor"), valid_mask=good
    ) as rec:
        for i in range(50):
            rec.push(scan(i, y))
        for i in range(n):
            result = rec.push(
                scan(i + 50, y + 8.1 / np.sqrt(n) * line(x, METALS[0][1]))
            )
            assert result.triggered == (i == n - 1)
        assert result.reason == f"met_MgI_{n}"
    assert read_pulses(tmp_path / "run", "A")[0].start == 4900000000
    with h5py.File(next((tmp_path / "run/events").glob("*.h5"))) as f:
        assert f["background_seq"][:].max() == 49
        assert len(f["line_centers_nm"]) == len(LINES_NM) + len(METALS)
        assert f["line_scores"].shape[1] == len(f["line_centers_nm"])
        assert f["frames"][-1]["reason"].decode() == result.reason
        np.testing.assert_allclose(
            f["excess_counts"][-1], 8.1 / np.sqrt(n) * line(x, METALS[0][1]), atol=1e-9
        )


def test_gaps_reset_integrator(tmp_path):
    x, good = example("usb650")
    y = np.full_like(x, 120.0)
    with Recorder(
        tmp_path / "run", x, {}, Settings.preset("meteor"), valid_mask=good
    ) as rec:
        for i in range(50):
            rec.push(scan(i, y))
        weak = y + 6 * line(x, METALS[1][1])
        assert not rec.push(scan(50, weak)).triggered
        assert rec.push(scan(52, weak)).state == "warming"


@pytest.mark.parametrize("station", ["maya", "usb650"])
def test_acquire_and_summary(tmp_path, station):
    x, good = example(station)
    spectra = np.full((75, len(x)), 120.0)
    spectra[51] += 6 * (line(x, [526.95]) + line(x, [537.15]))
    np.savez(
        tmp_path / "inject.npz",
        wavelength_nm=x,
        valid_mask=good,
        counts=spectra,
        utc_ns=np.arange(75) * 100000000,
        exposure_us=100000,
        saturation_counts=4095,
    )
    out = tmp_path / "out"
    assert (
        acquire.main(
            [
                "--backend",
                "replay",
                "--profile",
                "meteor",
                "--output",
                str(out),
                "--replay-file",
                str(tmp_path / "inject.npz"),
            ]
        )
        == 0
    )
    with h5py.File(out / "session.h5") as f, h5py.File(out / "scratch.h5") as s:
        assert f["frames"][51]["reason"] == b"met_pair_1"
        assert json.loads(f.attrs["metadata_json"])["detector_profile"] == "meteor"
        assert json.loads(f.attrs["settings_json"])["background_s"] == 5
        np.testing.assert_allclose(s["counts"][:], spectra)
    with h5py.File(tmp_path / "features.h5", "x") as f:
        _summarize(out, f)
        assert f["features"].shape == (75, 19)


def test_meteor_control_guards(tmp_path):
    with pytest.raises(SystemExit):
        acquire.main(
            [
                "--backend",
                "sim",
                "--profile",
                "meteor",
                "--paired-blocks",
                str(tmp_path),
                "--output",
                str(tmp_path / "never"),
            ]
        )
    for name in ("USB650", "Maya2000Pro"):
        with patch("fulgurspec.gui.subprocess.Popen") as spawn:
            start_worker(
                tmp_path,
                name,
                "Hardware",
                "test-only",
                100,
                False,
                {},
                dict(profile="meteor", covered_dark=True, storm_hours=12),
            )
            args = spawn.call_args.args[0]
            assert "--spool" in args and "--covered-dark" in args
            assert args[args.index("--profile") + 1] == "meteor"
            assert float(args[args.index("--duration-s") + 1]) == 43200


def test_console_meteor_and_back(tmp_path):
    import tkinter as tk
    from fulgurspec.gui import Console

    root = tk.Tk()
    root.withdraw()
    try:
        with patch("fulgurspec.gui.recovery.active_jobs", return_value=[]):
            console = Console(root, appearance_path=tmp_path / "appearance.txt")
        console.profile.set("Meteor")
        console.apply_profile()
        assert console.paired_button.instate(["disabled"])
        for name, row in console.channels.items():
            assert row["scratch"].instate(["disabled"]) and row["spool"].get()
            assert row["exposure"].get() == "100"
            assert (
                row["options"]["ntp_server"] and row["options"]["profile"] == "meteor"
            )
            assert "85" in row["optics"].get()
            row["mode"].set("Recorded example")
            console.mode_changed(name)
            row["mode"].set("Hardware")
            console.mode_changed(name)
            assert row["exposure"].get() == "100"
        console.profile.set("Lightning")
        console.apply_profile()
        assert not console.paired_button.instate(["disabled"])
        assert all(row["exposure"].get() == "50" for row in console.channels.values())
    finally:
        root.destroy()
