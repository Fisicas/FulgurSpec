"""Render the public Storm Window preview from the measured spectrum."""

import argparse
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.ticker import MaxNLocator


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/maya_storm_composite_1s_v01.npz"
MARK = ROOT / "docs/images/storm-window-v03/a-spectral-horizon-176.png"
OUTPUT = ROOT / "docs/images/fulgurspec-storm-window-social-v04.png"
WINDOW_NM = (710, 895)
COMPLEXES = (
    (746.8, "N I"),
    (777.4, "O I"),
    (821.6, "N I"),
    (844.6, "O I"),
    (868.0, "N I"),
)


def render(source, mark, output):
    with np.load(source, allow_pickle=False) as record:
        wavelength = record["wavelength_nm"]
        valid = record["valid_mask"]
        excess = np.where(valid, record["mean_excess"], np.nan)
    if not np.all(np.diff(wavelength) > 0):
        raise ValueError("The preview expects increasing native air wavelengths.")
    show = (wavelength >= WINDOW_NM[0]) & (wavelength <= WINDOW_NM[1])
    low, high = np.nanmin(excess[show]), np.nanmax(excess[show])

    # Keep every native vertex, including the excursions within narrow lines.
    with plt.rc_context({"path.simplify": False}):
        paper, dark, green = "#e8f0ee", "#101c2b", "#1f696b"
        cyan, white, muted, grid = "#83e8e0", "#f4f7f6", "#a6b9c5", "#3a5060"
        fig = plt.figure(figsize=(12.8, 6.4), dpi=100, facecolor=dark)
        fig.add_artist(
            Rectangle(
                (0, 0.667),
                1,
                0.333,
                transform=fig.transFigure,
                fc=paper,
                ec="none",
                zorder=-1,
            )
        )
        # Place the badge in output pixels so its embedded curve receives
        # no second image resampling pass.
        badge = plt.imread(mark)
        if badge.shape[:2] != (176, 176):
            raise ValueError("The banner requires the native 176 px badge.")
        fig.figimage(badge, xo=306, yo=444, origin="upper", zorder=1)

        title = fig.text(
            0.398, 0.915, "Fulgur", color=dark, size=46, weight="bold", va="top"
        )
        fig.canvas.draw()
        title_end = title.get_window_extent().x1 / fig.bbox.width
        fig.text(
            title_end, 0.915, "Spec", color=green, size=46, weight="bold", va="top"
        )
        fig.text(
            0.401, 0.760, "Atmospheric lightning spectroscopy", color=dark, size=19
        )

        fig.text(
            0.046,
            0.565,
            "Mean lightning emission spectrum",
            color=white,
            size=22,
            weight="bold",
        )
        fig.text(
            0.957,
            0.571,
            "Background-subtracted signal (counts/scan)",
            color=muted,
            ha="right",
            size=13,
        )

        ax = fig.add_axes([0.084, 0.137, 0.871, 0.382], facecolor=dark)
        ax.set_xlim(*WINDOW_NM)
        ax.set_ylim(min(low, 0) - 0.04 * high, high * 1.31)
        ax.set_xticks(np.arange(720, 891, 20))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=3, steps=[1, 2, 2.5, 5, 10]))
        ax.tick_params(colors=muted, labelsize=12, length=0, pad=7)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color(grid)
        ax.grid(axis="y", color=grid, alpha=0.85, lw=0.65, linestyle=(0, (2, 4)))
        ax.plot(
            wavelength[show],
            excess[show],
            color=cyan,
            lw=1.05,
            zorder=3,
            solid_joinstyle="bevel",
            solid_capstyle="butt",
            snap=False,
        )
        for center, species in COMPLEXES:
            near = (np.abs(wavelength - center) < 1.5) & valid
            peak = np.flatnonzero(near)[np.nanargmax(excess[near])]
            ax.annotate(
                species,
                (wavelength[peak], excess[peak]),
                xytext=(0, 8),
                textcoords="offset points",
                ha="center",
                va="bottom",
                color=white,
                size=13,
                weight="bold",
            )
        fig.text(0.525, 0.039, "Wavelength in air (nm)", ha="center", color=muted, size=13)
        fig.add_artist(Line2D([0.046, 0.957], [0.667, 0.667], color=cyan, lw=1.3))
        with output.open("xb") as stream:
            fig.savefig(
                stream,
                format="png",
                dpi=100,
                facecolor=dark,
                metadata={"Software": None},
            )
        plt.close(fig)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--mark", type=Path, default=MARK)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    render(args.source, args.mark, args.output)
