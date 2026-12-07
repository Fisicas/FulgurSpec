"""Render the README banner and social preview and capture the two real Windows storm-example views."""

import argparse
import tempfile
import tkinter as tk
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib.figure import Figure
from PIL import Image

from render_console import ROOT, capture_client
from fulgurspec.gui import Console
from fulgurspec.storm_example import SOURCE, LINES

OUTPUT = ROOT / "docs" / "images"


def hero(output):
    x, _, y = np.loadtxt(SOURCE, delimiter=",", skiprows=1).T
    ink, muted, cyan = "#eaf0f4", "#a5b9c7", "#8feaea"
    fig = Figure(figsize=(12.8, 6.4), dpi=100, facecolor="#101e2d")
    badge = fig.add_axes([0.046, 0.772, 0.087, 0.174])
    badge.imshow(Image.open(OUTPUT / "storm-window-v03" / "a-spectral-horizon-176.png"))
    badge.axis("off")
    fig.text(0.15, 0.853, "FulgurSpec", size=39, weight="bold", color=ink)
    fig.text(0.152, 0.786, "Atmospheric lightning spectroscopy", size=16, color=muted)
    ax = fig.add_axes([0.075, 0.19, 0.87, 0.50], facecolor="none")
    ax.plot(x, y, color=cyan, lw=1.45)
    ax.set_xlim(710, 895)
    ax.set_ylim(-0.045, 1.22)
    ax.set_yticks([0, 0.5, 1])
    ax.set_xticks(np.arange(720, 896, 20))
    ax.tick_params(colors=muted, labelsize=11, length=3)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(muted)
    ax.grid(axis="y", color="#405061", alpha=0.52)
    ax.set_xlabel("Wavelength (nm)", color=muted, fontsize=12)
    for w, species in LINES[1:]:
        height = np.nanmax(y[abs(x - w) < 2])
        ax.annotate(
            f"{species}   {w:.1f}",
            (w, height),
            xytext=(0, 9),
            textcoords="offset points",
            ha="center",
            color=ink,
            fontsize=11,
        )
    fig.text(
        0.075,
        0.057,
        "Maya2000Pro   /   18-window equal-event mean",
        color=ink,
        fontsize=13,
    )
    fig.text(
        0.945,
        0.057,
        "Relative to fitted O I 777.4 nm",
        ha="right",
        color=muted,
        fontsize=12,
    )
    with (output / "maya-mean-hero-v01.png").open("xb") as out:
        fig.savefig(out, format="png")


def social_preview(output):
    x, _, y = np.loadtxt(SOURCE, delimiter=",", skiprows=1).T
    fig = Figure(figsize=(12.8, 6.4), dpi=100, facecolor="#101e2d")
    icon = fig.add_axes([.065, .58, .15, .30])
    with Image.open(OUTPUT / "storm-window-v03" / "a-spectral-horizon-176.png") as badge:
        icon.imshow(badge)
    icon.axis("off")
    fig.text(.246, .733, "FulgurSpec", fontsize=55, weight="bold", color="#eaf0f4")
    fig.text(.249, .632, "Atmospheric lightning spectroscopy", fontsize=23, color="#c7d9e1")
    ax = fig.add_axes([.075, .157, .85, .392], facecolor="none")
    ax.plot(x, y, color="#8feaea", lw=2)
    ax.set(xlim=(710, 895), ylim=(-.045, 1.13))
    ax.set_axis_off()
    fig.text(.075, .075, "Maya2000Pro", fontsize=16, color="#c7d9e1")
    fig.text(.925, .075, "710–895 nm", ha="right", fontsize=16, color="#c7d9e1")
    with (output / "fulgurspec-social-preview-v01.png").open("xb") as stream:
        fig.savefig(stream, format="png")


def screenshots(output):
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        root = tk.Tk()
        try:
            app = Console(root, appearance_path=Path(tmp) / "appearance.txt")
            root.geometry("1200x660+2800+100")
            app.tabs.select(app.storm_example)
            for mode, region in (("Light", "USB650 range"), ("Dark", "Near infrared")):
                app.appearance.set(mode)
                app.storm_example.region.set(region)
                root.update()
                app.storm_example.draw(app.palette)
                root.update()
                image = capture_client(
                    root.winfo_id(), root.winfo_width(), root.winfo_height()
                )
                with (output / f"maya-mean-{mode.lower()}-v01.png").open("xb") as out:
                    image.save(out, format="PNG")
        finally:
            root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New or empty output folder")
    parser.add_argument("--social-only", action="store_true")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context({"path.simplify": False}):
        social_preview(output)
        if not args.social_only:
            hero(output)
            screenshots(output)
