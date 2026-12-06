"""Build the provisional companion-app artwork from a real archived 50 ms spectrum."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyBboxPatch, Polygon
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
NIGHT, PANEL, PAPER, DIM = "#101a28", "#1b2c3f", "#f0f4f4", "#acc2ce"
GOLD, SKY, IRIS = "#ffc467", "#77d9e4", "#b5a8fa"


def mark(ax, variant):
    ax.set(xlim=(0, 1), ylim=(0, 1), aspect="equal")
    ax.axis("off")
    ax.add_patch(
        FancyBboxPatch(
            (0.025, 0.025),
            0.95,
            0.95,
            boxstyle="round,pad=0.002,rounding_size=.23",
            facecolor=PANEL,
            edgecolor="#34485b",
            lw=1.3,
        )
    )
    color = (GOLD, SKY, IRIS)[variant]
    if variant == 0:
        ax.add_patch(Circle((0.5, 0.5), 0.36, fill=False, color=color, lw=2.4))
        ax.add_patch(
            Polygon(
                [
                    (0.57, 0.85),
                    (0.30, 0.47),
                    (0.47, 0.47),
                    (0.38, 0.18),
                    (0.72, 0.58),
                    (0.55, 0.58),
                ],
                closed=True,
                color=color,
            )
        )
    elif variant == 1:
        for x, h in (
            (0.18, 0.13),
            (0.27, 0.27),
            (0.37, 0.08),
            (0.53, 0.46),
            (0.65, 0.22),
            (0.79, 0.30),
        ):
            ax.plot([x, x], [0.21, 0.21 + h], color=color, lw=3, solid_capstyle="round")
        ax.plot([0.34, 0.48, 0.43, 0.67], [0.76, 0.65, 0.62, 0.48], color=PAPER, lw=3)
    else:
        for i in range(3):
            y = 0.28 + 0.18 * i
            ax.plot(
                [0.15, 0.37, 0.41, 0.45, 0.56, 0.60, 0.64, 0.85],
                [y, y, y + 0.09 + i * 0.033, y, y, y + 0.045, y, y],
                color=color,
                lw=2.5,
            )


def trace():
    with np.load(ROOT / "examples/maya_event50.npz") as d:
        x, counts, t, keep = (
            d[k] for k in ("wavelength_nm", "counts", "utc_ns", "valid_mask")
        )
        target = 1796404972189156900
        i = int(np.argmin(abs(t - target)))
        baseline = np.median(counts[(t < target - 1e9) & (t >= target - 3e9)], axis=0)
        y = counts[i].astype(float) - baseline
        y[~keep] = np.nan
    return x, y


def make(directory):
    directory.mkdir(exist_ok=True, parents=True)
    x, y = trace()
    fig = plt.figure(figsize=(12.8, 6.4), facecolor=NIGHT)
    mark(fig.add_axes([0.061, 0.57, 0.13, 0.26]), 0)
    fig.text(
        0.225,
        0.764,
        "LightningKeeper",
        color=PAPER,
        fontsize=42,
        weight="bold",
        va="center",
    )
    fig.text(
        0.227, 0.657, "Atmospheric lightning spectroscopy", color=GOLD, fontsize=20
    )
    fig.text(
        0.062,
        0.483,
        "A forest-view flash  /  4 December 2026",
        color=PAPER,
        fontsize=12,
        weight="bold",
    )
    fig.text(
        0.062,
        0.435,
        "Maya2000Pro   ·   50 ms   ·   pre-flash background subtracted",
        color=DIM,
        fontsize=11,
    )
    a = fig.add_axes([0.064, 0.142, 0.87, 0.234], facecolor=NIGHT)
    a.plot(x, y, color=GOLD, lw=1.25)
    for nm, label in (
        (746.8, "N I"),
        (777.4, "O I"),
        (821.6, "N I"),
        (844.6, "O I"),
        (868.0, "N I"),
    ):
        nearest = np.abs(x - nm) < 1.5
        a.text(
            nm, np.nanmax(y[nearest]) + 45, label, ha="center", color=SKY, fontsize=9
        )
    a.set(
        xlim=(648, 910),
        ylim=(-80, 960),
        yticks=[],
        xticks=[650, 700, 750, 800, 850, 900],
    )
    a.set_xlabel("Wavelength (nm)", color=DIM, labelpad=4)
    a.tick_params(colors=DIM, length=3)
    a.spines[["top", "left", "right"]].set_visible(False)
    a.spines["bottom"].set_color("#3d5163")
    fig.savefig(directory / "social-preview.png", dpi=100, facecolor=NIGHT)
    plt.close(fig)
    icon = plt.figure(figsize=(2.56, 2.56), facecolor=NIGHT)
    mark(icon.add_axes([0.01, 0.01, 0.98, 0.98]), 0)
    icon.savefig(directory / "icon.png", dpi=100)
    plt.close(icon)
    with Image.open(directory / "icon.png") as im:
        im.convert("RGBA").save(
            directory / "app.ico",
            sizes=[
                (16, 16),
                (24, 24),
                (32, 32),
                (48, 48),
                (64, 64),
                (128, 128),
                (256, 256),
            ],
        )
    f = plt.figure(figsize=(12.8, 4.3), facecolor=NIGHT)
    for i, (name, desc) in enumerate(
        [
            ("LightningKeeper", "Companion to LightKeeper"),
            ("FulgurSpec", "A flash recorded in spectral lines"),
            ("StormLines", "Spectra ordered through a storm"),
        ]
    ):
        left = 0.035 + i * 0.329
        mark(f.add_axes([left + 0.070, 0.40, 0.165, 0.49]), i)
        f.text(
            left + 0.153,
            0.28,
            name,
            ha="center",
            fontsize=23,
            color=PAPER,
            weight="bold",
        )
        f.text(left + 0.153, 0.17, desc, ha="center", fontsize=10, color=DIM)
    f.savefig(directory / "naming-directions.png", dpi=100)
    plt.close(f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New directory for the historical design study",
    )
    output = parser.parse_args().output
    if output.exists():
        parser.error("Choose a new output directory for the historical design study.")
    make(output)
