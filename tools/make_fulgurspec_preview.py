"""Export the archived one-second Maya flash and draw the FulgurSpec preview."""

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import h5py
import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D


ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / "examples/maya_event10_1s.npz"
PREVIEW = ROOT / "docs/images/fulgurspec-social-preview-1s-v01.png"
MID_NS = 1796401092787088500
EVENT = "10"
PEAKS = (
    ("Hα", 656.281),
    ("N I", 746.831),
    ("O I", 777.417),
    ("O I", 794.760),
    ("N I", 821.75),
    ("O I", 844.636),
    ("N I", 868.25),
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def event_rows(catalog, filename):
    with (catalog / filename).open(encoding="utf-8", newline="") as stream:
        return [
            row
            for row in csv.DictReader(stream)
            if row["event"] == EVENT and row["table"] == "blocks"
        ]


def export_trace(run, catalog, calibration, output):
    (selected,) = event_rows(catalog, "qualifying_exposures.csv")
    controls = event_rows(catalog, "matched_control_rows.csv")
    exported = event_rows(catalog, "difference_spectra.csv")
    shard = run / selected["source_file"]
    row = int(selected["source_row_zero_based"])
    control_rows = np.array([int(c["control_row_zero_based"]) for c in controls])
    if any(c["control_source_file"] != shard.name for c in controls):
        raise ValueError("Event and controls must come from the same hourly shard")
    manifest = json.loads((catalog / "snapshot_manifest.json").read_text())
    calibration_sha = digest(calibration)
    if calibration_sha != manifest["calibration_sha256"]:
        raise ValueError("Calibration differs from the original catalog")
    snapshot = next(item for item in manifest["files"] if item["file"] == shard.name)
    coefficients = json.loads(calibration.read_text())["result"][
        "coefficients_low_to_high"
    ]
    with h5py.File(shard, "r") as source:
        blocks = source["blocks"]
        mid_ns = int(blocks["t_wall_ns"][row])
        if mid_ns != MID_NS or mid_ns != int(selected["t_wall_ns"]):
            raise ValueError(
                "Selected row does not contain the cataloged event midpoint"
            )
        device = source["wavelength_nm_device"][:]
        wavelength = np.polynomial.polynomial.polyval(
            np.arange(device.size), coefficients
        )
        np.testing.assert_array_equal(
            blocks["int_us"][control_rows], np.full(len(control_rows), 50000)
        )
        signal = blocks["mean"][row]
        background = np.median(blocks["mean"][control_rows], axis=0)
        residual = signal - background
        valid = np.array([r["masked_in_fits"] == "False" for r in exported])
        np.testing.assert_array_equal(
            np.arange(device.size), [int(r["zero_based_pixel"]) for r in exported]
        )
        for data, key, tolerance in (
            (wavelength, "calibrated_air_wavelength_nm", 1e-9),
            (device, "device_wavelength_nm", 1e-9),
            (signal, "event_counts_per_scan", 1e-6),
            (background, "control_median_counts_per_scan", 0.0002),
            (residual, "excess_counts_per_scan", 0.0002),
        ):
            np.testing.assert_allclose(
                data, [float(r[key]) for r in exported], rtol=0, atol=tolerance
            )
        control_times = blocks["t_wall_ns"][control_rows]
        for timestamp, c in zip(control_times, controls, strict=True):
            recorded_ms = int(timestamp) // 1_000_000
            expected = datetime.fromisoformat(c["control_timestamp_EST"])
            assert recorded_ms == round(expected.timestamp() * 1000)
        capture = dict(
            event=10,
            instrument="Maya2000Pro",
            series="blocks/mean",
            source_file=shard.name,
            source_row_zero_based=row,
            source_sha256=digest(shard),
            original_snapshot_sha256=snapshot["byte_sha256"],
            calibration_sha256=calibration_sha,
            camera_view="Forest, horizontal, 600 micrometre fiber through a screen",
            start_utc_ns=int(blocks["t_start_wall_ns"][row]),
            end_utc_ns=int(blocks["t_end_wall_ns"][row]),
            mid_utc_ns=mid_ns,
            integration_us=int(blocks["int_us"][row]),
            scan_count=int(blocks["n_scans"][row]),
            saturated_scans=int(blocks["n_saturated_scans"][row]),
            background="Per-pixel median of nearby catalog-selected quiet blocks on both sides",
            ordinate="Detector counts per 50 ms scan",
        )
    if (
        capture["scan_count"] != 20
        or capture["integration_us"] != 50000
        or capture["saturated_scans"] != 0
    ):
        raise ValueError("Unexpected acquisition settings for the displayed block")
    if len(controls) != 36 or not np.all(np.diff(wavelength) > 0):
        raise ValueError("Unexpected number of control blocks or wavelength order")
    with output.open("xb") as stream:
        np.savez_compressed(
            stream,
            wavelength_air_nm=wavelength,
            wavelength_device_nm=device,
            valid_mask=valid,
            block_mean_counts_per_scan=signal,
            control_median_counts_per_scan=background,
            excess_counts_per_scan=residual,
            control_rows_zero_based=control_rows,
            control_mid_utc_ns=control_times,
            metadata_json=json.dumps(capture),
        )
    print(f"Verified {device.size} native pixels against the catalog. Saved {output}")


def render(source, output):
    with np.load(source, allow_pickle=False) as record:
        wave = record["wavelength_air_nm"]
        excess = np.where(
            record["valid_mask"], record["excess_counts_per_scan"], np.nan
        )
        meta = json.loads(str(record["metadata_json"]))
    instant = datetime.fromtimestamp(
        meta["mid_utc_ns"] // 1_000_000_000, tz=timezone.utc
    )
    timestamp = f"{instant:%H:%M:%S}.{meta['mid_utc_ns'] // 1_000_000 % 1000:03d} UTC"
    midnight, ink, cool, ice, grid = (
        "#101d2a",
        "#f4f7f5",
        "#a9bbc5",
        "#73e2da",
        "#334754",
    )
    fig = plt.figure(figsize=(12.8, 6.4), dpi=100, facecolor=midnight)
    word = fig.text(
        0.055, 0.910, "Fulgur", va="top", fontsize=52, weight="bold", color=ink
    )
    fig.canvas.draw()
    word_width = word.get_window_extent().width / fig.bbox.width
    fig.text(
        0.055 + word_width,
        0.910,
        "Spec",
        va="top",
        fontsize=52,
        weight="bold",
        color=ice,
    )
    fig.text(
        0.059, 0.734, "Time-resolved lightning spectroscopy", color=ink, fontsize=19
    )
    fig.text(
        0.945,
        0.858,
        f"{instant:%d %b %Y}".upper(),
        color=cool,
        ha="right",
        fontsize=12,
        family="monospace",
    )
    fig.text(
        0.945, 0.800, timestamp, color=ink, ha="right", fontsize=15, family="monospace"
    )
    fig.add_artist(Line2D([0.057, 0.946], [0.671, 0.671], color=grid, lw=1))

    ax = fig.add_axes([0.093, 0.169, 0.848, 0.393], facecolor=midnight)
    ax.set(
        xlim=(640, 900),
        ylim=(-15, 1005),
        yticks=[0, 400, 800],
        xticks=[650, 700, 750, 800, 850, 900],
    )
    ax.grid(axis="y", color=grid, lw=0.65, linestyle=(0, (2, 4)))
    ax.spines[["top", "left", "right"]].set_visible(False)
    ax.spines["bottom"].set_color(grid)
    ax.tick_params(colors=cool, which="both", labelsize=11, length=0, pad=7)
    ax.plot(wave, excess, color=ice, lw=1.6, solid_joinstyle="round", zorder=3)
    for name, position in PEAKS:
        near = np.abs(wave - position) < 1.4
        pixel = np.flatnonzero(near)[np.nanargmax(excess[near])]
        x, y = wave[pixel], excess[pixel]
        ax.annotate(
            name,
            (x, y),
            xytext=(0, 10),
            textcoords="offset points",
            ha="center",
            va="bottom",
            color=ink,
            fontsize=11,
            weight="bold",
        )
    fig.text(0.059, 0.604, "Excess signal", color=ink, fontsize=14, weight="bold")
    fig.text(0.179, 0.606, "counts per scan", color=cool, fontsize=12)
    fig.text(0.512, 0.069, "Air wavelength (nm)", ha="center", color=cool, fontsize=12)
    fig.text(
        0.945,
        0.607,
        f"Maya2000Pro   /   {meta['scan_count']} × {meta['integration_us'] // 1000} ms   /   1 s mean",
        ha="right",
        color=ice,
        fontsize=13,
    )
    with output.open("xb") as stream:
        fig.savefig(stream, format="png", dpi=100, facecolor=midnight)
    plt.close(fig)
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser(
        "export", help="Verify original data and export the compact trace"
    )
    export.add_argument("run", type=Path)
    export.add_argument("maya_catalog", type=Path)
    export.add_argument("calibration_json", type=Path)
    export.add_argument("--output", type=Path, default=TRACE)
    plot = commands.add_parser(
        "render", help="Draw from the bundled trace without the original run"
    )
    plot.add_argument("--source", type=Path, default=TRACE)
    plot.add_argument("--output", type=Path, default=PREVIEW)
    args = parser.parse_args()
    if args.command == "export":
        export_trace(args.run, args.maya_catalog, args.calibration_json, args.output)
    else:
        render(args.source, args.output)


if __name__ == "__main__":
    main()
