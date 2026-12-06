"""Render the measured 650–900 nm storm composite into three instrument badges."""

import argparse
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Circle
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs/images/storm-window-v02"
COMPOSITE = ROOT / "examples/maya_storm_composite_1s_v01.npz"
NAMES = ("a-spectral-horizon", "b-emission-band", "c-spectral-rim")
TITLES = ("Spectral horizon", "Emission band", "Spectral rim")
DESCRIPTIONS = (
    "The lightning channel meets the measured\nO I peak near 777 nm.",
    "Wavelength runs across the slit. Brighter\nstripes mark stronger emission.",
    "The trace follows the lower rim. Stronger\nemission reaches farther inward.",
)
SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
ICE, TEAL, SKY = "#a8f5f1", "#73e7de", "#122337"
BAND_COLORS = LinearSegmentedColormap.from_list(
    "emission", ["#192538", "#783e37", "#f39151", "#ffe0a4", "#fff7d6"]
)


def load_trace(source):
    with np.load(source, allow_pickle=False) as data:
        wave = data["wavelength_nm"]
        visible = (wave >= 650) & (wave <= 900)
        wave = wave[visible]
        excess = data["mean_excess"][visible].copy()
        valid = data["valid_mask"][visible] & np.isfinite(excess)
        n_events = len(data["event_ids"])
    if not valid.any() or np.any(np.diff(wave) <= 0):
        raise ValueError(
            "Expected increasing native air wavelengths and valid samples."
        )
    excess[~valid] = np.nan
    maximum = np.nanmax(excess)
    if maximum <= 0:
        raise ValueError("The displayed window has no positive peak.")
    return wave, excess / maximum, n_events


def emission_bins(wave, amplitude, columns):
    """Use the strongest valid sample in each display column for the emission slit."""
    edges = np.linspace(650, 900, columns + 1)
    index = np.clip(np.searchsorted(edges, wave, side="right") - 1, 0, columns - 1)
    values = np.full(columns, np.nan)
    good = np.isfinite(amplitude)
    np.fmax.at(values, index[good], amplitude[good])
    return edges, np.arcsinh(8 * np.maximum(values, 0)) / np.arcsinh(8)


def draw_icon(variant, size, wave, amplitude, plate, *, svg_output=None):
    dpi = 100
    fig = Figure(figsize=(size / dpi, size / dpi), dpi=dpi)
    FigureCanvasAgg(fig)
    fig.patch.set_alpha(0)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set(xlim=(0, 1), ylim=(1, 0), aspect="equal")
    ax.set_axis_off()

    # Matplotlib line widths are points. Give small exports a one-pixel floor.
    def width(fraction, min_px):
        return 72 / dpi * max(size * fraction, min_px)

    disk = Circle((0.5, 0.5), 0.474, fc=SKY, ec="none")
    ax.add_patch(disk)
    image = ax.imshow(
        plate,
        extent=(0.026, 0.974, 0.974, 0.026),
        zorder=1,
        interpolation="lanczos",
        resample=True,
    )
    image.set_clip_path(disk)
    if size <= 48:
        # At this scale the thin channel in the illustration averages into the sky.
        # Reinforce its main bends. This is the artwork, separate from the data.
        for xp, yp, weight in (
            (
                [
                    0.438,
                    0.407,
                    0.414,
                    0.481,
                    0.476,
                    0.437,
                    0.443,
                    0.489,
                    0.478,
                    0.503,
                    0.510,
                ],
                [
                    0.224,
                    0.273,
                    0.300,
                    0.354,
                    0.380,
                    0.422,
                    0.450,
                    0.493,
                    0.543,
                    0.583,
                    0.636,
                ],
                1.0,
            ),
            (
                [0.477, 0.520, 0.546, 0.584, 0.642],
                [0.366, 0.395, 0.399, 0.430, 0.476],
                0.68,
            ),
        ):
            ax.plot(
                0.026 + 0.948 * np.array(xp),
                0.026 + 0.948 * np.array(yp),
                color="#f2fafb",
                lw=width(0.009, weight),
                zorder=2,
                solid_capstyle="round",
            )
    u = (wave - 650) / 250
    if variant == 0:
        x, y = 0.143 + 0.714 * u, 0.794 - 0.168 * amplitude
        (line,) = ax.plot(
            x,
            y,
            color=ICE,
            lw=width(0.0026, 0.78),
            zorder=3,
            solid_joinstyle="bevel",
            solid_capstyle="butt",
            snap=False,
        )
        line.set_gid("measured-spectrum")
        line.get_path().should_simplify = False
        line.set_clip_path(disk)
    elif variant == 1:
        # Keep the detector axis linear. A peak-preserving column is useful when
        # a 1.6 nm line at icon scale occupies less than one screen pixel.
        edges, levels = emission_bins(
            wave, amplitude, min(384, max(8, round(size * 0.77)))
        )
        xpos = 0.11 + (edges - 650) / 250 * 0.78
        y1, y2 = 0.663, 0.813
        band = ax.pcolormesh(
            xpos,
            [y1, y2],
            levels[None, :],
            shading="flat",
            vmin=0,
            vmax=1,
            cmap=BAND_COLORS,
            zorder=3,
            antialiased=False,
            edgecolors="none",
        )
        band.set_clip_path(disk)
        for height in (y1, y2):
            (rail,) = ax.plot(
                [xpos[0], xpos[-1]],
                [height, height],
                color="#85a6ae",
                alpha=0.76,
                lw=width(0.0025, 0.45),
                zorder=3,
            )
            rail.set_clip_path(disk)
    else:
        theta = np.deg2rad(153 - 126 * u)
        radius = 0.433 - 0.185 * amplitude
        x, y = 0.5 + radius * np.cos(theta), 0.5 + radius * np.sin(theta)
        (rim,) = ax.plot(x, y, color=TEAL, lw=width(0.009, 1.1), **LINE_STYLE)
        rim.set_clip_path(disk)
    ax.add_patch(
        Circle(
            (0.5, 0.5), 0.475, fc="none", ec="#11263a", lw=width(0.020, 1.1), zorder=4
        )
    )
    ax.add_patch(
        Circle(
            (0.5, 0.5), 0.470, fc="none", ec="#8ed5dc", lw=width(0.009, 0.68), zorder=5
        )
    )
    # Encode the plotted canvas as PNG. The storm illustration is an input layer.
    output = io.BytesIO()
    with matplotlib.rc_context(
        {"path.simplify": False, "svg.hashsalt": "fulgurspec-horizon"}
    ):
        fig.savefig(output, format="png", transparent=True, dpi=dpi)
        if svg_output is not None:
            svg = io.BytesIO()
            fig.savefig(
                svg,
                format="svg",
                transparent=True,
                dpi=dpi,
                metadata={"Date": None, "Creator": None},
            )
            with svg_output.open("xb") as out:
                out.writelines(
                    line.rstrip() + b"\n" for line in svg.getvalue().splitlines()
                )
    output.seek(0)
    with Image.open(output) as img:
        return img.convert("RGBA")


LINE_STYLE = {"zorder": 3, "solid_joinstyle": "round", "solid_capstyle": "round"}


def save_vector_trace(path, wave, amplitude, count):
    # Use a separate SVG subpath for each run of valid pixels. There is no
    # line bridging a bad channel and no graphical simplification of the data.
    points = []
    move = True
    for nm, height in zip(wave, amplitude, strict=True):
        if np.isfinite(height):
            points.append(
                f"{'M' if move else 'L'}{5 + 4 * (nm - 650):.5f},{200 - 180 * height:.5f}"
            )
            move = False
        else:
            move = True
    shape = " ".join(points)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1010" height="215" viewBox="0 0 1010 215">\n'
        "<title>Mean Maya2000Pro lightning spectrum, December 4, 2026</title>\n"
        f"<desc>Equal weight for {count} one-second candidate windows. Left to right, 650 to 900 nm "
        "in air at 4 drawing units per nm. Zero counts per scan at y=200. The highest valid mean "
        "excess in the window is scaled to y=20. Detector samples are joined in native order "
        "with gaps at masked channels.</desc>\n"
        f'<path d="{shape}" fill="none" stroke="#4cbcb7" stroke-width="2.6" '
        'stroke-linecap="round" stroke-linejoin="round"/>\n</svg>\n'
    )
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(svg)


def make_board(path, variants, n_events):
    w, h = 1380, 664
    fig = plt.figure(figsize=(w / 100, h / 100), dpi=100, facecolor="#f0f3f3")
    charcoal, muted = "#142a36", "#415c66"

    def label(x, y, s, **kwargs):
        fig.text(
            x / w,
            1 - y / h,
            s,
            va="top",
            color=kwargs.pop("color", charcoal),
            fontfamily=kwargs.pop("fontfamily", "DejaVu Sans"),
            **kwargs,
        )

    def sample(image, x, y, size):
        axis = fig.add_axes((x / w, 1 - (y + size) / h, size / w, size / h))
        axis.imshow(
            np.asarray(image), interpolation="hanning" if size > 64 else "nearest"
        )
        axis.set_axis_off()

    label(45, 31, "FulgurSpec", weight="bold", fontsize=31)
    label(47, 92, "Storm Window", fontsize=18)
    label(
        w - 46,
        59,
        f"{n_events} event windows  /  650–900 nm",
        ha="right",
        color=muted,
        fontfamily="DejaVu Sans Mono",
        fontsize=13,
    )
    for idx, (big, sizes) in enumerate(variants):
        left = 45 + idx * 443
        panel = fig.add_axes(
            (left / w, 1 - 467 / h, 406 / w, 316 / h), facecolor="#fdfefe"
        )
        panel.set(xticks=[], yticks=[])
        for edge in panel.spines.values():
            edge.set_color("#c4d1d4")
        sample(big, left + 62, 164, 282)
        label(left + 2, 492, "ABC"[idx], color="#35797d", fontsize=16, weight="bold")
        label(left + 33, 489, TITLES[idx], fontsize=19, weight="bold")
        label(
            left + 2, 533, DESCRIPTIONS[idx], fontsize=12, color=muted, linespacing=1.40
        )
        sample(sizes[32], left + 2, 605, 32)
        sample(sizes[16], left + 48, 614, 16)
        label(
            left + 79,
            611,
            "32 px   /   16 px",
            color=muted,
            fontfamily="DejaVu Sans Mono",
            fontsize=10,
        )
    fig.savefig(path, dpi=100)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output_directory", type=Path, help="New, empty output directory"
    )
    parser.add_argument("--source", type=Path, default=COMPOSITE)
    parser.add_argument("--plate", type=Path, default=ASSETS / "storm-illustration.png")
    parser.add_argument(
        "--horizon-only",
        action="store_true",
        help="Export the selected line-only badge, its banner size and editable SVG.",
    )
    args = parser.parse_args()
    folder = args.output_directory
    folder.mkdir(parents=True, exist_ok=True)
    stems = NAMES[:1] if args.horizon_only else NAMES
    names = [folder / (stem + ext) for stem in stems for ext in (".png", ".ico")]
    board = folder / "storm-window-directions-v02.png"
    vector = folder / "storm-mean-trace.svg"
    badge_svg = folder / "a-spectral-horizon.svg"
    banner_badge = folder / "a-spectral-horizon-176.png"
    extras = [badge_svg, banner_badge] if args.horizon_only else [board, vector]
    if any(p.exists() for p in [*names, *extras]):
        parser.error("Choose a directory without previous rendered outputs.")
    wave, amplitude, count = load_trace(args.source)
    plate = plt.imread(args.plate)
    variants = []
    for idx, stem in enumerate(stems):
        large = draw_icon(
            idx,
            1024 if args.horizon_only else 512,
            wave,
            amplitude,
            plate,
            svg_output=badge_svg if args.horizon_only else None,
        )
        small = {px: draw_icon(idx, px, wave, amplitude, plate) for px in SIZES}
        large.save(folder / (stem + ".png"))
        large.save(
            folder / (stem + ".ico"),
            sizes=[(px, px) for px in SIZES],
            append_images=list(small.values()),
        )
        variants.append((large, small))
    if args.horizon_only:
        draw_icon(0, 176, wave, amplitude, plate).save(banner_badge)
    else:
        make_board(board, variants, count)
        save_vector_trace(vector, wave, amplitude, count)


if __name__ == "__main__":
    main()
