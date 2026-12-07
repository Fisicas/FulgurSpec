"""Read-only display of the measured storm mean bundled with the station."""

from pathlib import Path
import tkinter as tk
from tkinter import ttk

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

SOURCE = (
    Path(__file__).resolve().parents[1] / "examples" / "maya-event-equal-mean-v01.csv"
)
LINES = (
    (656.28, "Hα"),
    (746.83, "N I"),
    (777.417, "O I"),
    (821.75, "N I"),
    (844.636, "O I"),
    (868.25, "N I"),
)
RANGES = {"USB650 range": (339.85617, 1025.03414), "Near infrared": (710, 895)}


class StormExample(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=16)
        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(
            header, text="Maya2000Pro  ·  Equal-event mean", style="Strong.TLabel"
        ).pack(side="left")
        self.region = tk.StringVar(value="USB650 range")
        select = ttk.Combobox(
            header,
            state="readonly",
            textvariable=self.region,
            values=list(RANGES),
            width=18,
        )
        select.pack(side="right")
        select.bind("<<ComboboxSelected>>", lambda _: self.draw(self.palette))
        self.figure = Figure(figsize=(9, 4.5), layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        ttk.Label(
            self,
            text="18 optical trigger windows  ·  50 ms exposures  ·  Pre-flash sky subtracted",
        ).pack(side="bottom", anchor="w")
        self.canvas.get_tk_widget().pack(fill="both", expand=True, pady=12)
        self.data = None

    def draw(self, palette):
        self.palette = palette
        if self.data is None:
            self.data = np.loadtxt(SOURCE, delimiter=",", skiprows=1)
        x, _, y = self.data.T
        self.figure.clear()
        self.figure.set_facecolor(palette.field)
        ax = self.figure.subplots()
        ax.set_facecolor(palette.field)
        ax.plot(x, y, color=palette.accent, lw=1.2)
        ax.set_xlim(RANGES[self.region.get()])
        ax.set_ylim(-0.07, 1.24)
        ax.set_xlabel("Wavelength (nm)", color=palette.text)
        ax.set_ylabel("Mean excess / fitted O I 777.4 nm height", color=palette.text)
        ax.tick_params(colors=palette.muted)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color(palette.border)
        ax.grid(axis="y", color=palette.border, alpha=0.35)
        for w, species in LINES:
            if ax.get_xlim()[0] <= w <= ax.get_xlim()[1]:
                height = np.nanmax(y[abs(x - w) < 2])
                ax.annotate(
                    f"{species}\n{w:.1f}",
                    (w, height),
                    xytext=(0, 9),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                    color=palette.text,
                )
        self.canvas.draw()
