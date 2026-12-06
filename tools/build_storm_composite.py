"""Build an equal-event mean of native one-second Maya lightning spectra.

Inputs are a closed LightKeeper run, its calibrated four-line event catalog,
and the same-instrument Hg/Ar calibration. Output includes the per-event
differences and the exact archive rows for each background.
"""

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import h5py
import numpy as np


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def iso_ns(stamp):
    # The archived catalog expresses times at millisecond precision.
    delta = datetime.fromisoformat(stamp) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 10**9 + delta.microseconds * 1000


def block_index(run):
    names = []
    parts = []
    axis = None
    for path in sorted(run.glob("spectra_*.h5")):
        with h5py.File(path, "r") as data:
            if "blocks" not in data:
                continue
            this_axis = data["wavelength_nm_device"][:]
            if axis is None:
                axis = this_axis
            np.testing.assert_array_equal(axis, this_axis)
            table = data["blocks"]
            values = {
                k: table[k][:]
                for k in (
                    "t_wall_ns",
                    "t_start_wall_ns",
                    "t_end_wall_ns",
                    "n_scans",
                    "int_us",
                    "n_saturated_scans",
                    "segment",
                )
            }
            n = len(values["t_wall_ns"])
            values.update(file=np.full(n, len(names), dtype=int), row=np.arange(n))
            names.append(path.name)
            parts.append(values)
    if not parts:
        raise ValueError("No block means in the input run")
    blocks = {key: np.concatenate([v[key] for v in parts]) for key in parts[0]}
    if not np.all(np.diff(blocks["t_wall_ns"]) > 0):
        raise ValueError("Expected chronologically ordered, unique block midpoints")
    return blocks, names, axis


def select_rows(events, blocks):
    t = blocks["t_wall_ns"]
    good = (
        (blocks["int_us"] == 50000)
        & (blocks["n_saturated_scans"] == 0)
        & (blocks["n_scans"] > 0)
    )
    quiet = good.copy()
    for event in events:
        # A half-second guard around the complete multi-row event support.
        # Include the catalog timestamps' one-millisecond truncation.
        lo = iso_ns(event["first_support_EST"]) - 500_000_000
        hi = iso_ns(event["last_support_EST"]) + 501_000_000
        quiet &= (blocks["t_end_wall_ns"] < lo) | (blocks["t_start_wall_ns"] > hi)
    selected, controls = [], []
    for event in events:
        target = iso_ns(event["representative_EST"])
        i = int(np.argmin(np.abs(t - target)))
        if not (
            good[i]
            and blocks["t_start_wall_ns"][i] <= target + 999_999
            and target <= blocks["t_end_wall_ns"][i]
        ):
            raise ValueError(
                f"No unsaturated 50 ms block contains the representative time of event {event['event']}"
            )
        dt = np.abs(t - t[i])
        same_segment = blocks["segment"] == blocks["segment"][i]
        c = np.flatnonzero(
            quiet & same_segment & (dt >= 2_000_000_000) & (dt <= 20_200_000_000)
        )
        if len(c) < 10 or not (min(c) < i < max(c)):
            raise ValueError(
                f"Insufficient bracketing quiet blocks for event {event['event']}"
            )
        selected.append(i)
        controls.append(c)
    if len(set(selected)) != len(selected):
        raise ValueError("Two event windows selected the same constituent block")
    if np.intersect1d(selected, np.concatenate(controls)).size:
        raise ValueError("An event block was included in a background")
    return np.array(selected), controls


def read_events(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def anchor(event):
    return event["representative_EST"], event["representative_table"]


def build(run, catalog, calibration, historical_catalog, output):
    metadata_path = run / "run_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
    state = json.loads((run / "run_state.json").read_text(encoding="utf-8-sig"))
    if state["status"] != "closed":
        raise ValueError("Use a closed acquisition for the archived composite")
    events = read_events(catalog)
    historical = read_events(historical_catalog)
    prior = {anchor(e): int(e["event"]) for e in historical}
    historical_ids = np.array([prior.get(anchor(e), 0) for e in events])
    if len(prior) != len(historical) or sorted(
        historical_ids[historical_ids > 0]
    ) != sorted(prior.values()):
        raise ValueError(
            "Historical events must each match exactly one closed-catalog representative"
        )
    ids = np.array([int(e["event"]) for e in events])
    if not len(ids) or len(set(ids)) != len(ids):
        raise ValueError("Event IDs must be nonempty and unique")
    cal = json.loads(calibration.read_text(encoding="utf-8-sig"))
    device = metadata["device"]
    if cal["meta"]["device"]["serial"] != device["serial"]:
        raise ValueError(
            "The wavelength calibration does not belong to this instrument"
        )
    blocks, names, device_nm = block_index(run)
    if (device_nm[0], device_nm[-1]) != (
        cal["meta"]["device"]["wl_first"],
        cal["meta"]["device"]["wl_last"],
    ):
        raise ValueError(
            "Wavelength calibration fingerprint differs from the recorded instrument"
        )
    wave = np.polynomial.polynomial.polyval(
        np.arange(len(device_nm)), cal["result"]["coefficients_low_to_high"]
    )
    if not np.all(np.diff(wave) > 0):
        raise ValueError("Calibrated wavelength axis is not increasing")
    valid = np.ones(len(wave), dtype=bool)
    valid[metadata["hot_pixels"]["hot"] + metadata["hot_pixels"]["cold"]] = False
    selected, controls = select_rows(events, blocks)
    flat_controls = np.concatenate(controls)
    needed = np.unique(np.r_[selected, flat_controls])
    values = {}
    used_files = {}
    for k in np.unique(blocks["file"][needed]):
        path = run / names[k]
        subset = needed[blocks["file"][needed] == k]
        rows = blocks["row"][subset]
        with h5py.File(path, "r") as data:
            np.testing.assert_array_equal(
                data["blocks/t_wall_ns"][rows], blocks["t_wall_ns"][subset]
            )
            values.update(
                zip(subset, data["blocks/mean"][rows].astype(np.float64), strict=True)
            )
        used_files[path.name] = sha256(path)
    event_counts = np.stack([values[i] for i in selected])
    backgrounds = np.stack(
        [np.median(np.stack([values[j] for j in c]), axis=0) for c in controls]
    )
    differences = event_counts - backgrounds
    if not np.all(np.isfinite(differences[:, valid])):
        raise ValueError("Nonfinite counts on valid detector pixels")
    mean_excess = differences.mean(axis=0)
    summary = dict(
        instrument="Maya2000Pro",
        view="Horizontal forest through screen, 600 µm fiber",
        series="blocks/mean",
        integration_us=50000,
        event_count=len(events),
        screen="four optical multiplets, including 777, 822, 845 and 868 nm",
        ordinate="Signed excess detector counts per constituent 50 ms scan",
        selection="One slot containing each representative catalog timestamp; nearest slot midpoint",
        control="Median of unsaturated same-segment 50 ms block means 2.0–20.2 s away in midpoint, vetoing all catalog event supports with half-second guard",
        combination="Arithmetic mean of event differences, unit weight per event",
        calibrant_sha256=sha256(calibration),
        run_metadata_sha256=sha256(metadata_path),
        event_catalog_sha256=sha256(catalog),
        historical_catalog_sha256=sha256(historical_catalog),
        historical_id_convention="0 denotes a new closed-run event",
        source_sha256=used_files,
        software={"numpy": np.__version__, "h5py": h5py.__version__},
    )
    products = dict(
        wavelength_nm=wave,
        wavelength_device_nm=device_nm,
        valid_mask=valid,
        mean_excess=mean_excess,
        median_excess=np.median(differences, axis=0),
        event_excess=differences,
        event_background=backgrounds,
        event_ids=ids,
        event_historical_id=historical_ids,
        event_source_table=np.array([e["representative_table"] for e in events]),
        event_qualified_slots=np.array([int(e["qualified_slots"]) for e in events]),
        event_qualified_frames=np.array(
            [int(e["qualified_raw_frames"]) for e in events]
        ),
        event_target_utc_ns=np.array([iso_ns(e["representative_EST"]) for e in events]),
        event_start_utc_ns=blocks["t_start_wall_ns"][selected],
        event_end_utc_ns=blocks["t_end_wall_ns"][selected],
        event_mid_utc_ns=blocks["t_wall_ns"][selected],
        event_n_scans=blocks["n_scans"][selected],
        source_files=np.array(names),
        event_file_index=blocks["file"][selected],
        event_row=blocks["row"][selected],
        control_offsets=np.r_[0, np.cumsum([len(c) for c in controls])],
        control_file_index=blocks["file"][flat_controls],
        control_row=blocks["row"][flat_controls],
        control_mid_utc_ns=blocks["t_wall_ns"][flat_controls],
        metadata_json=json.dumps(summary, ensure_ascii=False, sort_keys=True),
    )
    with output.open("xb") as stream:
        np.savez_compressed(stream, **products)
    print(
        f"{len(events)} unique events, {len(flat_controls)} background references, {valid.sum()} valid pixels. {output}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Closed LightKeeper Maya run directory")
    parser.add_argument("catalog", type=Path, help="Final event_catalog.csv")
    parser.add_argument(
        "calibration", type=Path, help="Same-instrument Hg/Ar calibration JSON"
    )
    parser.add_argument(
        "historical_catalog", type=Path, help="Earlier catalog for preserving event IDs"
    )
    parser.add_argument("output", type=Path, help="New NPZ path")
    args = parser.parse_args()
    build(
        args.run, args.catalog, args.calibration, args.historical_catalog, args.output
    )
