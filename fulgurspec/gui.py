"""Two-recorder desktop console and offline HDF5 event browser."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import tkinter as tk
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import filedialog, messagebox, ttk

import h5py
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from PIL import Image, ImageTk

from . import DISPLAY_NAME
from . import appearance
from . import recovery
from .storm_example import StormExample
from .detector import Settings
from .disk_usage import DiskTrend, sample_disk

METEOR_AIM = "Bare fiber, approx. 85 deg elevation"
USB_VIEW = "USB650 range"
USB_BOUNDS = (339.85617, 1025.03414)
CHANNELS = {"Maya2000Pro": "maya", "USB650": "usb650"}
STATION_ICON = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "images"
    / "storm-window-v03"
    / "a-spectral-horizon.ico"
)


def utc_string(utc_ns: int) -> str:
    seconds, nanos = divmod(int(utc_ns), 10**9)
    return (
        datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        + f".{nanos // 1000000:03d} UTC"
    )


@dataclass
class ActiveRun:
    directory: Path
    stop_file: Path
    log: Path
    process: subprocess.Popen


class StormRun:
    """Reattachable run handle; control files live on the station system disk."""

    def __init__(self, job):
        self.job = job
        self.config = recovery.read(job / "job.json")
        self.stop_file = job / "stop"
        self.log = job / "recovery.log"
        self.process = self
        self.directory = Path(self.config["volume"]["path"]) / self.config["name"]
        self.available = True
        self.wait_message = ""

    def update(self):
        base = recovery.resolve_path(self.config["volume"])
        self.available = base is not None
        try:
            current = recovery.read(self.job / "current.json")
        except FileNotFoundError:
            current = {"name": self.config["name"]}
        if base is not None:
            self.directory = base / current["name"]
        self.segment = current.get("index", 1)
        try:
            self.wait_message = recovery.read(self.job / "wait.json")["message"]
        except FileNotFoundError:
            self.wait_message = ""

    def poll(self):
        return 0 if (self.job / "finished").exists() else None


def start_worker(base, channel, mode, serial, exposure, spool, metadata, options=None):
    """Start an isolated recorder process. Its io and lifetime are independent of Tk."""
    if channel not in CHANNELS:
        raise ValueError("Select a supported recorder.")
    if not str(base).strip():
        raise ValueError("Choose a recording folder.")
    if not np.isfinite(exposure) or not 0 < exposure <= 60000:
        raise ValueError(
            "Enter a positive integration time in milliseconds (maximum 60,000)."
        )
    if mode not in ("Simulation", "Hardware", "Recorded example"):
        raise ValueError("Select a recorder source.")
    simulation = mode == "Simulation"
    replay = mode == "Recorded example"
    serial = f"SIM-{CHANNELS[channel].upper()}" if simulation else serial.strip()
    if not replay and not serial:
        raise ValueError(
            "Enter the hardware serial printed on the instrument or in its LightKeeper metadata."
        )
    options = options or {}
    detector_settings = {
        k: float(options[k])
        for k in (
            "pre_s",
            "post_s",
            "background_s",
            "pair_sigma",
            "oxygen_sigma",
            "broadband_sigma",
        )
        if k in options
    }
    profile = options.get("profile", "lightning")
    meteor = profile == "meteor"
    if meteor:
        if options.get("paired_blocks"):
            raise ValueError(
                "Use the individual Start buttons for full meteor scratch."
            )
        spool = True
        detector_settings["metal_sigma"] = float(options.get("metal_sigma", 8))
        if not 0 < float(options.get("storm_hours", 12)) <= 168:
            raise ValueError("Choose a recording length of up to 168 hours.")
    preset = Settings.preset(profile, **detector_settings)
    if (
        meteor
        and not replay
        and exposure * preset.min_background_frames >= 1000 * preset.background_s
    ):
        raise ValueError("Increase the background interval to fit at least 12 scans.")
    if meteor and not replay and os.name == "nt":
        import ctypes

        volume = Path(base).resolve().anchor
        fs = ctypes.create_unicode_buffer(64)
        if ctypes.windll.kernel32.GetVolumeInformationW(
            volume, None, 0, None, None, None, fs, len(fs)
        ) and fs.value.upper() in ("FAT", "FAT32"):
            raise ValueError(
                "Choose exFAT or NTFS for overnight scratch. FAT32 limits files to 4 GiB."
            )
    mask = options.get("pixel_mask", "").strip()
    if mask and not Path(mask).is_file():
        raise ValueError("The pixel mask file could not be found.")
    offset = options.get("clock_offset_ms", "").strip()
    uncertainty = options.get("clock_uncertainty_ms", "").strip()
    if offset and not np.isfinite(float(offset)):
        raise ValueError("Clock offset must be finite.")
    if uncertainty and (not np.isfinite(float(uncertainty)) or float(uncertainty) < 0):
        raise ValueError("Clock uncertainty must be finite and nonnegative.")
    base = Path(base).expanduser().resolve()
    control = base / ".controls"
    control.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    prefix = {"Simulation": "sim_", "Recorded example": "replay_", "Hardware": ""}[mode]
    name = f"{stamp}_{prefix}{CHANNELS[channel]}_{uuid.uuid4().hex[:8]}"
    run = base / name
    meta = control / f"{name}.json"
    with meta.open("x", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2, ensure_ascii=False)
    stop_file = control / f"{name}.stop"
    log = control / f"{name}.log"
    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        "-m",
        "fulgurspec.acquire",
        "--backend",
        "replay" if replay else ("sim" if simulation else CHANNELS[channel]),
        "--output",
        str(run),
        "--integration-ms",
        str(exposure),
        "--metadata",
        str(meta),
        "--stop-file",
        str(stop_file),
    ]
    if meteor:
        command.extend(["--profile", "meteor"])
        if not options.get("recovery") and not replay:
            command.extend(
                ["--duration-s", str(float(options.get("storm_hours", 12)) * 3600)]
            )
    if replay:
        fixture = (
            Path(__file__).resolve().parents[1]
            / "examples"
            / f"{CHANNELS[channel]}_event50.npz"
        )
        if not fixture.is_file():
            raise FileNotFoundError(f"Missing recorded example: {fixture}")
        command.extend(["--replay-file", str(fixture)])
    else:
        command.extend(["--serial", serial])
    if options.get("paired_blocks"):
        command.extend(
            [
                "--paired-blocks",
                str(options["paired_blocks"]),
                "--block-station",
                CHANNELS[channel],
            ]
        )
    elif spool:
        command.append("--spool")
    if options.get("covered_dark"):
        command.append("--covered-dark")
    if detector_settings:
        settings_file = control / f"{name}.settings.json"
        with settings_file.open("x", encoding="utf-8") as handle:
            json.dump(detector_settings, handle, indent=2)
        command.extend(["--settings", str(settings_file)])
    if mask:
        command.extend(["--pixel-mask", str(Path(mask).resolve())])
    if not replay:
        for arg, value in [
            ("--ntp-server", options.get("ntp_server", "").strip()),
            ("--clock-offset-ms", offset),
            ("--clock-uncertainty-ms", uncertainty),
        ]:
            if value:
                command.extend([arg, value])
    if options.get("recovery") and not replay:
        job = recovery.arm(
            base, name, channel, command[6:], float(options["storm_hours"])
        )
        return StormRun(job)
    with log.open("xb") as output:
        proc = subprocess.Popen(
            command,
            cwd=Path(__file__).resolve().parents[1],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
    return ActiveRun(run, stop_file, log, proc)


def completed_events(folder: Path) -> list[Path]:
    events = folder if folder.name == "events" else folder / "events"
    return sorted(events.glob("event_*.h5")) if events.is_dir() else []


class EventFile:
    """Load the small frame index once, and fetch native spectra one row at a time."""

    def __init__(self, path):
        self.path = Path(path)
        with h5py.File(path, "r") as handle:
            self.wavelength = handle["wavelength_nm"][:]
            self.valid = handle["valid_mask"][:].astype(bool)
            self.background = handle["background_counts"][:]
            self.dark = (
                handle["covered_dark_counts"][:]
                if "covered_dark_counts" in handle
                else None
            )
            self.frames = handle["frames"][:]
            self.peaks = [int(i) for i in handle["pulses"]["peak_index"]]
            self.n_background = int(handle.attrs.get("background_n", 0))
            self.reason = str(handle.attrs.get("close_reason", ""))
            size = (len(self.frames), len(self.wavelength))
            if (
                not len(self.frames)
                or handle["raw_counts"].shape != size
                or handle["excess_counts"].shape != size
            ):
                raise ValueError("Event spectra and timestamp dimensions disagree.")
            if any(i < 0 or i >= len(self.frames) for i in self.peaks):
                raise ValueError("A pulse index is outside the saved frame range.")

    def spectra(self, index):
        with h5py.File(self.path, "r") as handle:
            raw = handle["raw_counts"][index].astype(float)
            excess = handle["excess_counts"][index].astype(float)
        return tuple(
            np.where(self.valid, a, np.nan) for a in (raw, self.background, excess)
        )


def set_axis(axis, ylabel, palette):
    axis.figure.set_facecolor(palette.field)
    axis.set_facecolor(palette.field)
    axis.set_ylabel(ylabel, color=palette.text, fontsize=9)
    axis.xaxis.label.set_color(palette.text)
    axis.spines[["bottom", "left"]].set_color(palette.border)
    axis.spines[["top", "right"]].set_visible(False)
    axis.tick_params(labelsize=8, colors=palette.muted)
    axis.grid(axis="y", color=palette.border, alpha=0.32)


class ReviewPane(ttk.Frame):
    def __init__(self, master, palette):
        super().__init__(master, padding=12)
        self.palette = palette
        self.event = None
        self.folder = None
        self.files = []
        self.current = -1
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(bar, text="Open run…", command=self.choose_run).pack(side="left")
        ttk.Button(bar, text="Open event…", command=self.choose_file).pack(
            side="left", padx=5
        )
        ttk.Button(bar, text="Refresh events", command=self.refresh).pack(side="left")
        self.archive_button = ttk.Button(
            bar, text="Compact archive…", command=self.compact_archive
        )
        self.archive_button.pack(side="left", padx=5)
        self.path_label = ttk.Label(bar, text="Select a run or a saved event.")
        self.path_label.pack(side="left", padx=10)
        self.region = tk.StringVar(value=USB_VIEW)
        region_select = ttk.Combobox(
            bar,
            textvariable=self.region,
            state="readonly",
            width=15,
            values=[
                USB_VIEW,
                "Full spectrum",
                "350–690 nm",
                "630–945 nm",
                "900 nm to limit",
            ],
        )
        region_select.pack(side="right")
        region_select.bind("<<ComboboxSelected>>", lambda e: self.redraw())
        side = ttk.Frame(self)
        side.grid(row=1, column=0, sticky="nsw", padx=(0, 10))
        ttk.Label(side, text="Saved events", style="Strong.TLabel").pack(
            anchor="w", pady=(2, 5)
        )
        self.listbox = tk.Listbox(
            side, width=18, height=14, exportselection=False, activestyle="none"
        )
        self.listbox.pack(side="left", fill="y", expand=True)
        scroll = ttk.Scrollbar(side, command=self.listbox.yview)
        scroll.pack(side="left", fill="y")
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.bind("<<ListboxSelect>>", self.select_event)
        fig = Figure(figsize=(7.4, 4.5), dpi=100, layout="constrained")
        self.raw_axis, self.excess_axis, self.time_axis = fig.subplots(
            3, 1, gridspec_kw={"height_ratios": [2.1, 2.1, 1]}
        )
        self.canvas = FigureCanvasTkAgg(fig, master=self)
        self.canvas.get_tk_widget().configure(background=palette.field)
        self.canvas.get_tk_widget().grid(row=1, column=1, sticky="nsew")
        self.canvas.mpl_connect("button_press_event", self.click_frame)
        controls = ttk.Frame(self)
        controls.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 2))
        controls.columnconfigure(2, weight=1)
        ttk.Button(controls, text="Previous pulse", command=lambda: self.jump(-1)).grid(
            row=0, column=0
        )
        ttk.Button(controls, text="Next pulse", command=lambda: self.jump(1)).grid(
            row=0, column=1, padx=5
        )
        self.slider = ttk.Scale(controls, from_=0, to=1, command=self.slide)
        self.slider.grid(row=0, column=2, sticky="ew", padx=12)
        ttk.Button(
            controls,
            text="‹ Frame",
            command=lambda: self.choose_index(self.current - 1),
        ).grid(row=0, column=3)
        ttk.Button(
            controls,
            text="Frame ›",
            command=lambda: self.choose_index(self.current + 1),
        ).grid(row=0, column=4)
        self.detail = ttk.Label(
            self,
            text="Event spectra use the native detector wavelength grid.",
            anchor="w",
        )
        self.detail.grid(row=3, column=0, columnspan=2, sticky="ew")
        self.format_empty_axes()

    def format_empty_axes(self):
        for axis, label in [
            (self.raw_axis, "Counts"),
            (self.excess_axis, "Excess counts"),
            (self.time_axis, "Score"),
        ]:
            set_axis(axis, label, self.palette)
        self.excess_axis.set_xlabel("Wavelength (nm)")
        self.time_axis.set_xlabel("Elapsed host time (s)")

    def compact_archive(self):
        from .archive import create_archive

        paths = []
        for label in ("first", "second"):
            run = filedialog.askdirectory(
                parent=self,
                title=f"Select the {label} closed station run (with scratch.h5)",
            )
            if not run:
                return
            paths.append(Path(run))
        output = filedialog.asksaveasfilename(
            parent=self,
            title="Create a new paired archive",
            defaultextension=".zip",
            filetypes=[("Compact storm archive", "*.zip")],
        )
        if not output:
            return
        result = SimpleQueue()
        self.archive_button.configure(text="Archiving…", state="disabled")

        def build():
            try:
                info = create_archive(*paths, output)
                result.put(
                    (
                        True,
                        f"{info['windows']} paired windows verified. Station windows with coverage or timing warnings: {info['station_windows_with_warnings']}.\n{output}",
                    )
                )
            except Exception as exc:
                result.put((False, str(exc)))

        def finish():
            try:
                ok, message = result.get_nowait()
            except Empty:
                self.after(250, finish)
                return
            self.archive_button.configure(text="Compact archive…", state="normal")
            (messagebox.showinfo if ok else messagebox.showerror)(
                "Compact archive", message, parent=self
            )

        Thread(target=build, name="paired archive").start()
        self.after(250, finish)

    def choose_run(self):
        path = filedialog.askdirectory(parent=self, title="Open recording directory")
        if path:
            self.open_run(Path(path))

    def open_run(self, path):
        self.folder = path
        self.event = None
        self.files = []
        self.listbox.delete(0, "end")
        self.refresh()
        if not self.files:
            self.event = None
            self.current = -1
            for axis in (self.raw_axis, self.excess_axis, self.time_axis):
                axis.clear()
            self.format_empty_axes()
            self.canvas.draw_idle()
            self.detail.configure(
                text="This directory contains no completed event files."
            )

    def refresh(self):
        if self.folder is None:
            return
        self.path_label.configure(text=self.folder.name)
        files = completed_events(self.folder)
        if files == self.files:
            return
        self.files = files
        selected = self.event.path if self.event is not None else None
        self.listbox.delete(0, "end")
        for fil in self.files:
            self.listbox.insert("end", fil.stem)
        if selected in self.files:
            self.listbox.selection_set(self.files.index(selected))
        elif self.files:
            self.listbox.selection_set(0)
            self.select_event()

    def choose_file(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Open completed event",
            filetypes=[("Event HDF5", "*.h5")],
        )
        if path:
            self.folder = Path(path).parent
            self.refresh()
            if Path(path) in self.files:
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(self.files.index(Path(path)))
            self.load(path)

    def select_event(self, _=None):
        sel = self.listbox.curselection()
        if sel:
            self.load(self.files[sel[0]])

    def load(self, path):
        try:
            event = EventFile(path)
        except (OSError, KeyError, ValueError, IndexError) as exc:
            messagebox.showerror("Cannot open event", str(exc), parent=self)
            return
        self.event = event
        self.current = -1
        self.slider.configure(to=max(1, len(event.frames) - 1))
        self.choose_index(event.peaks[0] if event.peaks else 0)

    def choose_index(self, index):
        if self.event is not None:
            self.slider.set(min(max(index, 0), len(self.event.frames) - 1))
            self.slide(self.slider.get())

    def redraw(self):
        if self.current >= 0:
            self.draw_frame()
        else:
            self.format_empty_axes()
            self.canvas.draw_idle()

    def slide(self, value):
        if self.event is None:
            return
        event = self.event
        idx = min(len(event.frames) - 1, max(0, round(float(value))))
        if idx == self.current:
            return
        self.current = idx
        self.frame_spectra = event.spectra(idx)
        self.draw_frame()

    def draw_frame(self):
        event, idx = self.event, self.current
        raw, background, excess = self.frame_spectra
        suffix = ""
        if event.dark is not None:
            raw, background = raw - event.dark, background - event.dark
            suffix = " − covered dark"
        p = self.palette
        for axis in (self.raw_axis, self.excess_axis, self.time_axis):
            axis.clear()
        self.raw_axis.plot(
            event.wavelength, raw, lw=0.9, color=p.text, label="Raw scan" + suffix
        )
        self.raw_axis.plot(
            event.wavelength,
            background,
            lw=0.9,
            color=p.secondary,
            label=f"Pre-flash background ({event.n_background} scans)" + suffix,
        )
        self.raw_axis.legend(
            loc="upper right", fontsize=8, frameon=False, ncol=2, labelcolor=p.text
        )
        self.excess_axis.plot(event.wavelength, excess, lw=1, color=p.accent)
        self.excess_axis.axhline(0, color=p.muted, lw=0.6)
        windows = {
            USB_VIEW: USB_BOUNDS,
            "350–690 nm": (350.0, 690.0),
            "630–945 nm": (630.0, 945.0),
        }
        if np.any(event.valid & (event.wavelength > 900)):
            windows["900 nm to limit"] = (
                900.0,
                float(event.wavelength[event.valid].max()),
            )
        bounds = windows.get(
            self.region.get(), (event.wavelength[0], event.wavelength[-1])
        )
        if self.region.get() in windows:
            self.raw_axis.set_xlim(bounds)
            self.excess_axis.set_xlim(bounds)
            visible = (
                (event.wavelength >= bounds[0])
                & (event.wavelength <= bounds[1])
                & event.valid
            )
            if visible.any():
                for axis, ys in [
                    (self.raw_axis, np.stack([raw[visible], background[visible]])),
                    (self.excess_axis, excess[visible]),
                ]:
                    low, high = np.nanmin(ys), np.nanmax(ys)
                    pad = max(1, (high - low) * 0.1)
                    axis.set_ylim(low - pad, high + pad)
        references = [
            (500.5, "N II"),
            (568.0, "N II"),
            (656.3, "Hα"),
            (746.8, "N I"),
            (777.4, "O I"),
            (821.8, "N I"),
            (844.6, "O I"),
            (868.2, "N I"),
            (906.1, "N I"),
            (926.6, "O I"),
            (939.3, "N I"),
            (986.2, "N I"),
            (1011.3, "N I"),
            (1053.9, "N I"),
        ]
        for wavelength, species in references:
            if bounds[0] <= wavelength <= bounds[1]:
                self.excess_axis.axvline(
                    wavelength, color=p.muted, lw=0.5, ls=":", alpha=0.75
                )
                if self.region.get() in windows:
                    self.excess_axis.text(
                        wavelength,
                        0.98,
                        f"{species} {wavelength:g}",
                        rotation=90,
                        transform=self.excess_axis.get_xaxis_transform(),
                        fontsize=7,
                        color=p.muted,
                        ha="right",
                        va="top",
                    )
        self.excess_axis.set_xlabel("Wavelength (nm)", fontsize=9)
        self.relative = (
            event.frames["mono_ns"] - int(event.frames[0]["mono_ns"])
        ) * 1e-9
        scores = event.frames["score"]
        self.time_axis.plot(self.relative, scores, color=p.text, lw=0.8)
        self.time_axis.scatter(
            self.relative[event.peaks], scores[event.peaks], s=20, color=p.secondary
        )
        self.time_axis.axvline(self.relative[idx], color=p.accent)
        self.time_axis.set_xlabel("Time from first saved frame (s)", fontsize=9)
        for axis, label in [
            (self.raw_axis, "Counts"),
            (self.excess_axis, "Excess counts"),
            (self.time_axis, "Score"),
        ]:
            set_axis(axis, label, p)
        row = event.frames[idx]
        flags = "   •   saturated" if row["saturated"] else ""
        if row["gap_before"]:
            flags += "   •   acquisition gap"
        if row["wall_step"]:
            flags += "   •   UTC clock step"
        if row["triggered"]:
            flags += "   •   " + row["reason"].decode("ascii", "replace")
        self.detail.configure(
            text=f"{utc_string(row['utc_ns'])}   •   Frame {idx + 1} of {len(event.frames)}   •   "
            f"{row['exposure_us'] / 1000:g} ms   •   {len(event.peaks)} pulse group(s){flags}"
        )
        self.canvas.draw_idle()

    def jump(self, direction):
        if self.event is None or not self.event.peaks:
            return
        peaks = self.event.peaks
        if direction > 0:
            target = next((i for i in peaks if i > self.current), peaks[-1])
        else:
            target = next((i for i in reversed(peaks) if i < self.current), peaks[0])
        self.choose_index(target)

    def click_frame(self, event):
        if (
            self.event is not None
            and event.inaxes is self.time_axis
            and event.xdata is not None
        ):
            self.choose_index(int(np.argmin(abs(self.relative - event.xdata))))


class Console:
    def __init__(self, root, *, appearance_path=None, monitor=None):
        self.root = root
        self.monitor = monitor
        self.appearance_path = appearance_path or appearance.preference_path()
        self.appearance = tk.StringVar(
            master=root, value=appearance.read_preference(self.appearance_path)
        )
        self.palette = self.selected_palette()
        self.next_appearance_check = 0.0
        appearance.apply_widgets(root, self.palette)
        self.runs = {}
        self.last_status = {}
        self.displayed = None
        self.closing = False
        self.after_id = None
        self.disk_trend = DiskTrend()
        self.disk_results = SimpleQueue()
        self.disk_key = None
        self.disk_worker = None
        self.last_disk_check = float("-inf")
        self.root.title(f"{DISPLAY_NAME}  |  Lightning recorder")
        with Image.open(STATION_ICON) as badge:
            self.header_icon = ImageTk.PhotoImage(
                badge.ico.getimage((48, 48)), master=root
            )
            if sys.platform == "win32":
                self.root.iconbitmap(default=str(STATION_ICON))
                self.root.iconbitmap(str(STATION_ICON))
            else:
                sizes = sorted(badge.ico.sizes(), reverse=True)
                icons = [
                    ImageTk.PhotoImage(badge.ico.getimage(size), master=root)
                    for size in sizes
                ]
                self.root.iconphoto(True, *icons)
        self.root.geometry("1080x760")
        self.root.minsize(850, 590)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Map>", self.window_mapped, add="+")
        header = ttk.Frame(root, padding=(18, 12))
        header.pack(fill="x")
        ttk.Label(
            header,
            text=DISPLAY_NAME,
            image=self.header_icon,
            compound="left",
            style="Title.TLabel",
            padding=(0, 0, 4, 0),
        ).pack(side="left")
        ttk.Label(header, text="Atmospheric spectroscopy", style="Muted.TLabel").pack(
            side="left", padx=15
        )
        self.clock = ttk.Label(header, style="Clock.TLabel")
        self.clock.pack(side="right")
        self.appearance_box = ttk.Combobox(
            header,
            values=appearance.MODES,
            state="readonly",
            width=8,
            textvariable=self.appearance,
        )
        self.appearance_box.pack(side="right", padx=(4, 18))
        ttk.Label(header, text="Appearance").pack(side="right")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=10)
        record = ttk.Frame(self.tabs, padding=10)
        self.review = ReviewPane(self.tabs, self.palette)
        self.tabs.add(record, text="   Record   ")
        self.tabs.add(self.review, text="   Review events   ")
        self.storm_example = StormExample(self.tabs)
        self.tabs.add(self.storm_example, text="   Storm example   ")
        record.columnconfigure(1, weight=1)
        record.rowconfigure(1, weight=1)
        common = ttk.Frame(record)
        common.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        common.columnconfigure(1, weight=1)
        ttk.Label(common, text="Recording folder").grid(row=0, column=0, sticky="w")
        self.base = tk.StringVar(value=str(Path.home() / "Documents" / DISPLAY_NAME))
        ttk.Entry(common, textvariable=self.base).grid(
            row=0, column=1, sticky="ew", padx=8
        )
        ttk.Button(common, text="Browse…", command=self.browse).grid(row=0, column=2)
        ttk.Label(common, text="Station").grid(row=0, column=3, padx=(12, 5))
        self.station = tk.StringVar()
        ttk.Entry(common, textvariable=self.station, width=18).grid(row=0, column=4)
        self.archive_job = None
        self.queue_button = ttk.Button(
            common, text="Queue paired archive…", command=self.queue_pair
        )
        self.queue_button.grid(row=0, column=5, padx=(8, 0))

        self.profile = tk.StringVar(value="Lightning")
        self.profile_box = ttk.Combobox(
            common,
            values=["Lightning", "Meteor"],
            state="readonly",
            textvariable=self.profile,
            width=13,
        )
        ttk.Label(common, text="Detection mode").grid(row=1, column=0, sticky="w")
        self.profile_box.grid(row=1, column=1, sticky="w", padx=8)
        self.profile_box.bind("<<ComboboxSelected>>", self.apply_profile)
        self.profile_note = ttk.Label(common, text="", style="Muted.TLabel")
        self.profile_note.grid(row=1, column=2, columnspan=3, sticky="w")
        self.paired_button = ttk.Button(
            common,
            text="Start paired blocks…",
            command=self.start_paired,
            state="disabled" if self.monitor else "normal",
        )
        self.paired_button.grid(row=1, column=5, pady=3)

        left = ttk.Frame(record)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 14))
        self.channels = {}
        for name in CHANNELS:
            frame = ttk.LabelFrame(left, text=name, padding=9)
            frame.pack(fill="x", pady=(0, 8))
            frame.columnconfigure(1, weight=1)
            mode = tk.StringVar(value="Simulation")
            mode_box = ttk.Combobox(
                frame,
                state="readonly",
                textvariable=mode,
                values=["Simulation", "Recorded example", "Hardware"],
                width=16,
            )
            serial = tk.StringVar()
            exposure = tk.StringVar(value="50")
            optics = tk.StringVar()
            fields = [
                (mode_box, "Source"),
                (ttk.Entry(frame, textvariable=serial, width=18), "Serial"),
                (ttk.Entry(frame, textvariable=exposure, width=18), "Integration (ms)"),
                (ttk.Entry(frame, textvariable=optics, width=18), "Optics / aim"),
            ]
            for idx, (widget, label) in enumerate(fields):
                ttk.Label(frame, text=label).grid(
                    row=idx, column=0, sticky="w", padx=(0, 9), pady=2
                )
                widget.grid(row=idx, column=1, sticky="ew", pady=2)
            spool = tk.BooleanVar(value=True)
            scratch = ttk.Checkbutton(
                frame, text="Keep scratch copy for paired events", variable=spool
            )
            scratch.grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
            status = ttk.Label(
                frame, text="Ready for simulation", style="Muted.TLabel", wraplength=260
            )
            status.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(4, 2))
            buttons = ttk.Frame(frame)
            buttons.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(3, 0))
            start = ttk.Button(
                buttons, text="Start", width=6, command=lambda n=name: self.start(n)
            )
            start.pack(side="left")
            stop = ttk.Button(
                buttons,
                text="Stop",
                width=6,
                command=lambda n=name: self.stop(n),
                state="disabled",
            )
            stop.pack(side="left", padx=4)
            inspect = ttk.Button(
                buttons,
                text="Events",
                width=7,
                command=lambda n=name: self.open_channel(n),
                state="disabled",
            )
            inspect.pack(side="left")
            setup = ttk.Button(
                buttons, text="Setup…", width=7, command=lambda n=name: self.setup(n)
            )
            setup.pack(side="left", padx=(4, 0))
            defaults = Settings()
            options = {
                key: str(getattr(defaults, key))
                for key in (
                    "pre_s",
                    "post_s",
                    "background_s",
                    "pair_sigma",
                    "oxygen_sigma",
                    "broadband_sigma",
                )
            }
            self.channels[name] = {
                "mode": mode,
                "serial": serial,
                "exposure": exposure,
                "optics": optics,
                "spool": spool,
                "fields": [w for w, label in fields],
                "scratch": scratch,
                "status": status,
                "start": start,
                "stop": stop,
                "inspect": inspect,
                "setup": setup,
                "options": options,
            }
            mode_box.bind(
                "<<ComboboxSelected>>", lambda e, n=name: self.mode_changed(n)
            )
            self.mode_changed(name)

        plot = ttk.Frame(record)
        plot.grid(row=1, column=1, sticky="nsew")
        plot.columnconfigure(0, weight=1)
        plot.rowconfigure(1, weight=1)
        strip = ttk.Frame(plot)
        strip.grid(row=0, column=0, sticky="ew")
        ttk.Label(strip, text="Live spectrum", style="Strong.TLabel").pack(side="left")
        ttk.Label(strip, text="Flash persistence").pack(side="left", padx=(18, 4))
        self.persistence_path = self.appearance_path.with_name("trace_persistence.txt")
        self.persistence = tk.StringVar(
            value=appearance.read_persistence(self.persistence_path)
        )
        self.persistence_box = ttk.Combobox(
            strip,
            textvariable=self.persistence,
            width=5,
            state="readonly",
            values=appearance.PERSISTENCE,
        )
        self.persistence_box.pack(side="left")
        self.persistence_box.bind("<<ComboboxSelected>>", self.change_persistence)
        self.live_region = tk.StringVar(value=USB_VIEW)
        region = ttk.Combobox(
            strip,
            textvariable=self.live_region,
            state="readonly",
            width=14,
            values=(USB_VIEW, "Full spectrum"),
        )
        region.pack(side="left", padx=8)
        region.bind("<<ComboboxSelected>>", lambda _: self.draw_status())
        self.traces = []
        self.trace_source = None
        self.flash_stamp = None
        self.selected = tk.StringVar(value=next(iter(CHANNELS)))
        self.tabs.bind("<<NotebookTabChanged>>", self.follow_review)
        self.next_review_check = 0.0
        self.uncover_prompted = set()
        select = ttk.Combobox(
            strip,
            values=list(CHANNELS),
            state="readonly",
            textvariable=self.selected,
            width=16,
        )
        select.pack(side="right")
        select.bind("<<ComboboxSelected>>", lambda e: self.draw_status())
        fig = Figure(figsize=(6.7, 4.5), dpi=100, layout="constrained")
        self.axis = fig.add_subplot()
        set_axis(self.axis, "Detector counts", self.palette)
        self.axis.set_xlabel("Wavelength (nm)")
        self.axis.set_xlim(USB_BOUNDS)
        (self.live_line,) = self.axis.plot([], [], lw=0.9, color=self.palette.accent)
        self.live = FigureCanvasTkAgg(fig, master=plot)
        self.live.get_tk_widget().configure(background=self.palette.field)
        self.live.get_tk_widget().grid(row=1, column=0, sticky="nsew")
        self.health = ttk.Label(
            plot,
            text="Frame timing and event counts appear during acquisition.",
            anchor="w",
            wraplength=600,
        )
        self.health.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.space = ttk.Label(plot, text="Checking recording volume…", wraplength=600)
        self.space.grid(row=3, column=0, sticky="ew", pady=(5, 0))
        self.appearance.trace_add("write", self.appearance_changed)
        if self.monitor:
            self.root.title(f"{DISPLAY_NAME} | Read-only storm monitor")
            self.tabs.tab(record, text="   Live monitor   ")
            common.grid_remove()
            left.grid_remove()
            select.pack_forget()
            self.review.open_run(self.monitor)
        for job in [] if self.monitor else recovery.active_jobs():
            storm = StormRun(job)
            name = storm.config["channel"]
            if name in self.channels:
                self.runs[name] = storm
                row = self.channels[name]
                args = storm.config["args"]
                notes = recovery.read(Path(args[args.index("--metadata") + 1]))
                if (
                    "--profile" in args
                    and args[args.index("--profile") + 1] == "meteor"
                ):
                    self.profile.set("Meteor")
                    self.apply_profile()
                self.station.set(notes.get("station", ""))
                row["optics"].set(notes.get("optics", ""))
                row["mode"].set(
                    "Simulation"
                    if args[args.index("--backend") + 1] == "sim"
                    else "Hardware"
                )
                row["serial"].set(args[args.index("--serial") + 1])
                row["exposure"].set(args[args.index("--integration-ms") + 1])
                row["spool"].set("--spool" in args)
                self.base.set(storm.config["volume"]["path"])
                self.selected.set(name)
                self.configure_controls(name, True)
        self.poll()

    def change_persistence(self, _=None):
        self.draw_status()
        try:
            appearance.save_persistence(self.persistence_path, self.persistence.get())
        except OSError as exc:
            messagebox.showerror(
                "Could not save trace preference", str(exc), parent=self.root
            )

    def selected_palette(self):
        mode = self.appearance.get()
        if mode == "System":
            return appearance.system_palette(self.root)
        return appearance.DARK if mode == "Dark" else appearance.LIGHT

    def window_mapped(self, event):
        if isinstance(event.widget, (tk.Tk, tk.Toplevel)):
            appearance.set_titlebar(event.widget, self.palette == appearance.DARK)

    def refresh_appearance(self):
        palette = self.selected_palette()
        if self.palette == palette:
            return
        self.palette = palette
        appearance.apply_widgets(self.root, palette)
        for window in [self.root, *self.root.winfo_children()]:
            if isinstance(window, (tk.Tk, tk.Toplevel)):
                window.configure(background=palette.surface)
                appearance.set_titlebar(window, palette == appearance.DARK)
        set_axis(self.axis, "Detector counts", palette)
        self.live_line.set_color(palette.accent)
        self.live.get_tk_widget().configure(background=palette.field)
        self.review.canvas.get_tk_widget().configure(background=palette.field)
        self.live.draw_idle()
        if self.tabs.select() == str(self.storm_example):
            self.storm_example.draw(palette)
        self.review.palette = palette
        self.review.redraw()

    def appearance_changed(self, *_):
        self.refresh_appearance()
        try:
            appearance.save_preference(self.appearance_path, self.appearance.get())
        except OSError as exc:
            messagebox.showwarning(
                "Appearance",
                f"The choice applies to this session. "
                f"Saving the preference failed: {exc}",
                parent=self.root,
            )

    def apply_profile(self, _=None):
        meteor = self.profile.get() == "Meteor"
        defaults = Settings.preset(self.profile.get().lower())
        self.profile_note.configure(
            text="Full scratch · individual Start" if meteor else ""
        )
        self.paired_button.configure(
            state="disabled" if meteor or self.monitor else "normal"
        )
        for name, row in self.channels.items():
            if name in self.runs and self.runs[name].process.poll() is None:
                continue
            options = row["options"]
            for key in (
                "background_s",
                "pre_s",
                "post_s",
                "pair_sigma",
                "oxygen_sigma",
                "broadband_sigma",
                "metal_sigma",
            ):
                options[key] = str(getattr(defaults, key))
            options["profile"] = defaults.profile
            if meteor:
                row["spool"].set(True)
                options["storm_hours"] = "12"
                if "ntp_server" not in options:
                    options["ntp_server"] = "time.windows.com"
                if not row["optics"].get():
                    row["optics"].set(METEOR_AIM)
            else:
                if options.get("ntp_server") == "time.windows.com":
                    options.pop("ntp_server")
                if row["optics"].get() == METEOR_AIM:
                    row["optics"].set("")
            row.pop("before_replay", None)
            row["exposure"].set("100" if meteor else "50")
            row["scratch"].configure(
                state="disabled" if meteor else "normal",
                text="Keep all meteor frames"
                if meteor
                else "Keep scratch copy for paired events",
            )
            self.mode_changed(name)

    def mode_changed(self, name):
        row = self.channels[name]
        mode = row["mode"].get()
        row["fields"][1].configure(state="normal" if mode == "Hardware" else "disabled")
        row["fields"][2].configure(
            state="disabled" if mode == "Recorded example" else "normal"
        )
        if mode == "Recorded example":
            row.setdefault("before_replay", row["exposure"].get())
            row["exposure"].set("50")
        elif "before_replay" in row:
            row["exposure"].set(row.pop("before_replay"))
        row["start"].configure(text="Replay" if mode == "Recorded example" else "Start")
        row["status"].configure(
            text={
                "Simulation": "Ready for simulation",
                "Hardware": "Ready for hardware",
                "Recorded example": "December 4, 2026  •  event 50",
            }[mode]
        )

    def configure_controls(self, name, running):
        row = self.channels[name]
        for index, widget in enumerate(row["fields"]):
            state = "readonly" if index == 0 else "normal"
            if index == 1 and row["mode"].get() != "Hardware":
                state = "disabled"
            if index == 2 and row["mode"].get() == "Recorded example":
                state = "disabled"
            widget.configure(state="disabled" if running else state)
        active = running or any(r.process.poll() is None for r in self.runs.values())
        self.profile_box.configure(state="disabled" if active else "readonly")
        row["scratch"].configure(
            state="disabled" if running or self.profile.get() == "Meteor" else "normal"
        )
        row["setup"].configure(state="disabled" if running else "normal")
        row["start"].configure(state="disabled" if running else "normal")
        row["stop"].configure(state="normal" if running else "disabled")

    def browse(self):
        folder = filedialog.askdirectory(
            parent=self.root, title="Choose recording root"
        )
        if folder:
            self.base.set(folder)

    def setup(self, name):
        row = self.channels[name]
        window = tk.Toplevel(self.root)
        window.configure(background=self.palette.surface)
        window.bind("<Map>", self.window_mapped, add="+")
        window.title(f"{DISPLAY_NAME}  |  {name} settings")
        window.transient(self.root)
        window.grab_set()
        pane = ttk.Frame(window, padding=14)
        pane.pack(fill="both", expand=True)
        values = {}
        groups = [
            (
                "Frame selection",
                [
                    ("background_s", "Pre-flash background (s)"),
                    ("pre_s", "Event pre-roll (s)"),
                    ("post_s", "Event post-roll (s)"),
                    ("oxygen_sigma", "O I 777 threshold (robust σ)"),
                    ("pair_sigma", "Two-line threshold (robust σ)"),
                    ("broadband_sigma", "Broadband threshold (robust σ)"),
                ],
            ),
            (
                "Station timing",
                [
                    ("ntp_server", "Optional NTP server"),
                    ("clock_offset_ms", "UTC reference minus host (ms)"),
                    ("clock_uncertainty_ms", "Clock offset uncertainty (ms)"),
                ],
            ),
            ("Detector mask", [("pixel_mask", "Valid-pixel mask (.npy)")]),
        ]
        meteor = row["options"].get("profile") == "meteor"
        if meteor:
            groups[0][1].append(("metal_sigma", "Mg or Na threshold (robust σ)"))
        idx = 0
        for heading, fields in groups:
            ttk.Label(pane, text=heading, style="Strong.TLabel").grid(
                row=idx, column=0, columnspan=3, sticky="w", pady=(8, 3)
            )
            idx += 1
            for key, title in fields:
                ttk.Label(pane, text=title).grid(
                    row=idx, column=0, sticky="w", padx=(0, 12)
                )
                values[key] = tk.StringVar(value=row["options"].get(key, ""))
                ttk.Entry(pane, textvariable=values[key], width=24).grid(
                    row=idx, column=1, sticky="ew", pady=2
                )
                if key == "pixel_mask":

                    def choose_mask():
                        path = filedialog.askopenfilename(
                            parent=window,
                            filetypes=[("Native valid-pixel mask", "*.npy")],
                        )
                        if path:
                            values["pixel_mask"].set(path)

                    ttk.Button(pane, text="Browse…", command=choose_mask).grid(
                        row=idx, column=2, padx=(4, 0)
                    )
                idx += 1

        recover = tk.BooleanVar(value=row["options"].get("recovery", False))
        hours = tk.StringVar(value=row["options"].get("storm_hours", "12"))
        ttk.Checkbutton(
            pane,
            text="Recover this storm after interruption or Windows sign-in",
            variable=recover,
        ).grid(row=idx, column=0, columnspan=3, sticky="w")
        idx += 1
        ttk.Label(
            pane,
            text="End recording after (hours)"
            if meteor
            else "If recovering, end after (hours)",
        ).grid(row=idx, column=0, sticky="w")
        ttk.Entry(pane, textvariable=hours, width=10).grid(
            row=idx, column=1, sticky="w"
        )
        idx += 1

        def apply_options():
            options = {k: v.get().strip() for k, v in values.items()}
            try:
                Settings(**{k: float(options[k]) for k, _ in groups[0][1]})
                if (meteor or recover.get()) and not 0 < float(hours.get()) <= 168:
                    raise ValueError(
                        "Storm duration must be above zero and at most 168 hours"
                    )
            except ValueError as exc:
                messagebox.showerror("Invalid settings", str(exc), parent=window)
                return
            row["options"] = dict(
                options,
                profile=self.profile.get().lower(),
                recovery=recover.get(),
                storm_hours=hours.get(),
            )
            window.destroy()

        ttk.Button(pane, text="Apply", command=apply_options).grid(
            row=idx, column=1, sticky="e", pady=(12, 0)
        )

    def start_paired(self):
        if self.monitor or self.profile.get() == "Meteor":
            return
        if any(run.process.poll() is None for run in self.runs.values()):
            messagebox.showinfo(
                "Paired blocks", "Start a new pair when both stations are idle."
            )
            return
        modes = {row["mode"].get() for row in self.channels.values()}
        if len(modes) != 1 or "Recorded example" in modes:
            messagebox.showerror(
                "Paired blocks",
                "Choose Hardware on both stations or Simulation on both.",
            )
            return
        if not self.base.get().strip():
            messagebox.showerror("Paired blocks", "Choose a recording folder.")
            return
        if not messagebox.askokcancel(
            "Start paired recording",
            "Record both stations and automatically release each verified block’s quiet scratch? "
            "Both stations keep full spectra around either trigger. Use the individual Start "
            "buttons to keep continuous scratch instead.",
            parent=self.root,
        ):
            return
        root = Path(self.base.get()).expanduser().resolve() / (
            "paired_" + uuid.uuid4().hex
        )
        for name in CHANNELS:
            if not self.start(name, paired_root=root):
                break

    def start(self, name, paired_root=None):
        if self.monitor:
            return
        row = self.channels[name]
        previous = self.runs.get(name)
        if previous is not None and previous.process.poll() is None:
            return
        options = dict(row["options"])
        if paired_root is not None:
            options["paired_blocks"] = paired_root
        if row["mode"].get() == "Hardware":
            covered = messagebox.askyesnocancel(
                "Covered detector reference",
                f"Collect 32 covered scans on {name}?\n\nCover the optical input before choosing Yes. "
                "Choose No to record the sky immediately, or Cancel to leave the recorder idle.",
                parent=self.root,
            )
            if covered is None:
                return
            options["covered_dark"] = covered
        try:
            active = start_worker(
                self.base.get(),
                name,
                row["mode"].get(),
                row["serial"].get(),
                float(row["exposure"].get()),
                row["spool"].get(),
                {
                    "station": self.station.get().strip(),
                    "optics": row["optics"].get().strip(),
                    "instrument_label": name,
                },
                options,
            )
        except (ValueError, OSError) as exc:
            messagebox.showerror("Cannot start recorder", str(exc), parent=self.root)
            return
        self.runs[name] = active
        self.last_status.pop(name, None)
        self.selected.set(name)
        self.configure_controls(name, True)
        self.draw_status()
        row["status"].configure(text="Starting recorder…")
        return True

    def queue_pair(self):
        if self.monitor or self.archive_job is not None:
            return
        runs = [self.runs.get(name) for name in CHANNELS]
        if any(r is None or r.process.poll() is not None for r in runs):
            messagebox.showinfo(
                "Paired archive",
                "Start both stations in this console with scratch enabled, then queue their archive.",
                parent=self.root,
            )
            return
        paths = [r.directory.resolve() for r in runs]
        if any(not (r / "scratch.h5").is_file() for r in paths):
            messagebox.showinfo(
                "Paired archive",
                "Both stations must be writing full-frame scratch.",
                parent=self.root,
            )
            return
        output = filedialog.asksaveasfilename(
            parent=self.root,
            title="Archive destination after both stations stop",
            defaultextension=".zip",
            filetypes=[("Compact storm archive", "*.zip")],
        )
        if not output:
            return
        output = Path(output).resolve()
        if output.exists() or any(output.is_relative_to(r) for r in paths):
            messagebox.showerror(
                "Paired archive",
                "Choose a new ZIP outside both run directories.",
                parent=self.root,
            )
            return
        release = (
            False
            if self.profile.get() == "Meteor"
            else messagebox.askyesnocancel(
                "Release scratch after verification?",
                "Release both scratch files after a verified archive with zero coverage warnings? "
                "Yes discards full spectra outside retained windows. No keeps both files for thunder or other follow-up. Cancel leaves the archive unqueued.",
                default="no",
                parent=self.root,
            )
        )
        if release is None:
            return
        log = output.with_suffix(".archive.log")
        command = [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "fulgurspec.finish_pair",
            *map(str, paths),
            str(output),
        ]
        if release:
            command.append("--release-scratch")
        try:
            with log.open("xb") as handle:
                child = subprocess.Popen(
                    command,
                    cwd=Path(__file__).resolve().parents[1],
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    start_new_session=os.name != "nt",
                )
        except OSError as exc:
            messagebox.showerror("Cannot queue archive", str(exc), parent=self.root)
            return
        self.archive_job = (child, log, output)
        self.queue_button.configure(text="Paired archive queued", state="disabled")

    def stop(self, name):
        run = self.runs.get(name)
        if run is not None and run.process.poll() is None:
            try:
                run.stop_file.touch(exist_ok=True)
            except OSError as exc:
                messagebox.showerror("Cannot request stop", str(exc), parent=self.root)
                return
            self.channels[name]["stop"].configure(state="disabled")
            self.channels[name]["status"].configure(text="Finishing the active event…")

    def follow_review(self, _=None):
        if self.tabs.select() == str(self.storm_example):
            if (
                self.storm_example.data is None
                or self.storm_example.palette != self.palette
            ):
                self.storm_example.draw(self.palette)
            return
        if self.tabs.select() != str(self.review):
            return
        if self.review.folder is None and self.runs:
            run = self.runs.get(self.selected.get()) or next(iter(self.runs.values()))
            self.review.open_run(run.directory)
        else:
            self.review.refresh()

    def open_channel(self, name):
        run = self.runs.get(name)
        if run is not None:
            self.review.open_run(run.directory)
            self.tabs.select(self.review)

    def draw_status(self):
        name = self.selected.get()
        data = self.last_status.get(name, {})
        token = (
            self.live_region.get(),
            self.persistence.get(),
            name,
            data.get("state"),
            data.get("frames"),
            data.get("events"),
            data.get("dropped"),
        )
        source = (name, getattr(self.runs.get(name), "directory", None))
        if self.trace_source != source:
            for _, line in self.traces:
                line.remove()
            self.traces.clear()
            self.trace_source = source
            self.displayed = None
            self.flash_stamp = None
        seconds = (
            0
            if self.persistence.get() == "Off"
            else int(self.persistence.get().split()[0])
        )
        now = time.perf_counter()
        fresh = token != self.displayed
        had_traces = bool(self.traces)
        for stamp, line in self.traces[:]:
            age = max(0, now - stamp)
            if age >= seconds:
                line.remove()
                self.traces.remove((stamp, line))
            else:
                line.set_color(self.palette.secondary)
                line.set_alpha(0.38 * (1 - age / seconds))
        if not fresh and not had_traces:
            return
        self.displayed = token
        x = data.get("wavelength_nm", [])
        y = data.get("counts", [])
        if x is not None and y is not None and len(x) == len(y) and len(x):
            if seconds and fresh:
                flash = data.get("flash_preview")
                if flash and flash["mono_ns"] != self.flash_stamp:
                    self.flash_stamp = flash["mono_ns"]
                    stamp = flash.get("display_ns", self.flash_stamp) / 1e9
                    if 0 <= now - stamp < seconds:
                        (line,) = self.axis.plot(
                            x,
                            flash["counts"],
                            lw=1,
                            color=self.palette.secondary,
                            alpha=0.38,
                            zorder=1,
                        )
                        self.traces.append((stamp, line))
            self.axis.set_ylabel(
                "Counts − covered dark"
                if data.get("dark_corrected_preview")
                else "Detector counts"
            )
            self.live_line.set_data(x, y)
            self.live_line.set_visible(not seconds)
            self.axis.set_xlim(
                USB_BOUNDS if self.live_region.get() == USB_VIEW else (min(x), max(x))
            )
            self.axis.relim(visible_only=True)
            self.axis.autoscale_view(scalex=False, scaley=True)
            if self.live_region.get() == USB_VIEW:
                visible = (np.asarray(x) >= USB_BOUNDS[0]) & (
                    np.asarray(x) <= USB_BOUNDS[1]
                )
                if visible.any() and (not seconds or self.traces):
                    ys = [
                        np.asarray(line.get_ydata(), dtype=float)[visible]
                        for line in [self.live_line, *(line for _, line in self.traces)]
                        if line.get_visible() and len(line.get_ydata()) == len(x)
                    ]
                    if np.isfinite(ys).any():
                        lo, hi = np.nanmin(ys), np.nanmax(ys)
                        pad = max(1, (hi - lo) * 0.06)
                        self.axis.set_ylim(lo - pad, hi + pad, auto=True)
        else:
            self.live_line.set_data([], [])
        self.live.draw_idle()
        if data:
            freq = data.get("cadence_hz")
            cadence = f"{freq:.1f} Hz" if isinstance(freq, (float, int)) else "—"
            dropped = data.get("dropped")
            detector = data.get("trigger_state", "")
            reason = data.get("reason", "")
            flags = [str(x) for x in (detector, reason) if x]
            if data.get("block_archive"):
                flags.append(data.get("block_progress") or str(data["block_archive"]))
            if data.get("saturated"):
                flags.append("saturated")
            peak = data.get("peak_counts")
            if peak is not None:
                flags.append(f"peak {peak:g} counts")
            if data.get("utc_ns"):
                flags.append(utc_string(data["utc_ns"]))
            line = (
                f"Scans processed/read {data.get('frames', 0):,}/{data.get('reads', 0):,}"
                f"     Events {data.get('events', 0)}     Cadence {cadence}"
            )
            line += f"     Reported drops {dropped if dropped is not None else '—'}"
            flags.append(f"peak queue {data.get('max_queue_depth', 0)} frames")
            flags.append(f"long read intervals {data.get('long_read_intervals', 0)}")
            if data.get("wall_clock_steps_over_20ms"):
                flags.append(
                    f"clock steps >20 ms: {data['wall_clock_steps_over_20ms']}"
                )
            self.health.configure(text=line + "\n" + "  •  ".join(flags))
        else:
            self.health.configure(text="Waiting for recorder status.")

    def update_disk(self):
        active = tuple(
            r.directory for r in self.runs.values() if r.process.poll() is None
        )
        selected = self.runs.get(self.selected.get())
        target = (
            str(selected.directory)
            if selected and selected.directory in active
            else self.base.get().strip()
        )
        key = (target, active)
        now = time.monotonic()
        try:
            completed_key, sample, error = self.disk_results.get_nowait()
        except Empty:
            pass
        else:
            if completed_key == key:
                label = error or self.disk_trend.describe(sample, now)
                self.space.configure(text=f"Recording volume   •   {label}")
        if self.disk_key == key and now - self.last_disk_check < 15:
            return
        if self.disk_worker is not None and self.disk_worker.is_alive():
            return
        if key != self.disk_key:
            self.space.configure(text="Checking recording volume…")
        self.disk_key = key
        self.last_disk_check = now
        if not target:
            self.space.configure(text="Choose a recording folder to check free space.")
            return

        def inspect():
            try:
                self.disk_results.put((key, sample_disk(target, active), None))
            except (OSError, StopIteration) as exc:
                self.disk_results.put(
                    (
                        key,
                        None,
                        f"Free space unavailable ({exc or 'folder inaccessible'})",
                    )
                )

        # A slow external or network drive must not hold the GUI's stop controls.
        self.disk_worker = Thread(
            target=inspect, name="recording-volume-status", daemon=True
        )
        self.disk_worker.start()

    def poll(self):
        now = time.monotonic()
        if self.archive_job is not None:
            child, log, output = self.archive_job
            if child.poll() is not None:
                self.archive_job = None
                self.queue_button.configure(
                    text="Queue paired archive…", state="normal"
                )
                try:
                    tail = log.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines()[-1]
                except (OSError, IndexError):
                    tail = "See archive log."
                (messagebox.showerror if child.returncode else messagebox.showinfo)(
                    "Paired archive", f"{tail}\n{output}\nLog: {log}", parent=self.root
                )
        if self.appearance.get() == "System" and now >= self.next_appearance_check:
            self.refresh_appearance()
            self.next_appearance_check = now + 2
        self.clock.configure(text=datetime.now(timezone.utc).strftime("%H:%M:%S UTC"))
        if self.monitor:
            try:
                status_file = self.monitor / "status.json"
                data = recovery.read(status_file)
                name = data.get("serial") or self.monitor.name
                self.selected.set(name)
                self.last_status[name] = data
                status = data.get("state", "")
                age = time.time() - status_file.stat().st_mtime
                if status == "recording" and age > 5:
                    status = f"last recorder update {age:.0f} s ago"
                self.space.configure(text=f"{name}  •  {status}  •  {self.monitor}")
                self.draw_status()
            except (OSError, ValueError) as exc:
                self.space.configure(text=f"Waiting for station status  •  {exc}")
            if now >= self.next_review_check:
                self.follow_review()
                self.next_review_check = now + 2
            self.after_id = self.root.after(500, self.poll)
            return
        for name, run in self.runs.items():
            row = self.channels[name]
            if isinstance(run, StormRun):
                old = run.directory
                run.update()
                if old != run.directory:
                    self.last_status.pop(name, None)
                    if self.review.folder == old:
                        self.review.open_run(run.directory)
            code = run.process.poll()
            try:
                if isinstance(run, StormRun) and not run.available:
                    raise FileNotFoundError
                status = json.loads(
                    (run.directory / "status.json").read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                status = self.last_status.get(name, {})
            self.last_status[name] = status
            if (
                status.get("state") == "awaiting uncover"
                and code is None
                and (
                    not isinstance(run, StormRun)
                    or (run.available and not run.wait_message)
                )
                and run.directory not in self.uncover_prompted
                and not run.stop_file.exists()
            ):
                self.uncover_prompted.add(run.directory)
                ready = messagebox.askokcancel(
                    "Covered reference saved",
                    f"Uncover the {name} optical input, then choose OK to start sky recording. "
                    "Cancel ends this run.",
                    parent=self.root,
                )
                try:
                    (
                        run.directory / "uncovered.confirmed"
                        if ready
                        else run.stop_file
                    ).touch()
                except OSError as exc:
                    self.uncover_prompted.discard(run.directory)
                    messagebox.showerror("Recorder control", str(exc), parent=self.root)
            if isinstance(run, StormRun) and not run.available:
                row["inspect"].configure(state="disabled")
            elif run.directory.is_dir():
                row["inspect"].configure(state="normal")
            if code is not None:
                self.configure_controls(name, False)
                msg = status.get("message", "")
                if code or status.get("state") == "error":
                    if not msg:
                        try:
                            tail = (
                                run.log.read_text(encoding="utf-8", errors="replace")
                                .strip()
                                .splitlines()
                            )
                            msg = tail[-1] if tail else ""
                        except OSError:
                            msg = ""
                    row["status"].configure(
                        text=f"Error ({code})  {msg[:180]}\nLog: {run.log.name}"
                    )
                else:
                    row["status"].configure(
                        text=f"Stopped  •  {status.get('frames', 0)} frames  •  {status.get('events', 0)} events"
                    )
            elif not run.stop_file.exists() and status:
                state = status.get("state", "Starting")
                row["status"].configure(
                    text=f"{state.capitalize()}  •  {status.get('frames', 0):,} frames  •  {status.get('events', 0)} events"
                )
            if isinstance(run, StormRun) and code is None:
                if (
                    run.available
                    and not run.wait_message
                    and not run.stop_file.exists()
                    and status
                ):
                    end = (
                        datetime.fromtimestamp(run.config["deadline"])
                        .astimezone()
                        .strftime("%H:%M %Z")
                    )
                    row["status"].configure(
                        text=f"{row['status']['text']}\nSegment {run.segment}  •  ends {end}"
                    )
                if (
                    not run.available
                    or run.wait_message
                    or run.stop_file.exists()
                    or not status
                ):
                    row["status"].configure(
                        text="Finishing storm…"
                        if run.stop_file.exists()
                        else run.wait_message
                        or (
                            "Starting storm…"
                            if run.available
                            else "Waiting for recording volume"
                        )
                    )
                if (
                    run.available
                    and "Uncover" in run.wait_message
                    and not (run.job / "sky-ready").exists()
                    and not run.stop_file.exists()
                ):
                    if messagebox.askokcancel(
                        "Interrupted covered calibration",
                        f"Uncover {name}, then confirm to resume. Cancel ends the storm.",
                        parent=self.root,
                    ):
                        (run.job / "sky-ready").touch()
                    else:
                        run.stop_file.touch()
        self.draw_status()
        self.update_disk()
        if now >= self.next_review_check:
            self.follow_review()
            self.next_review_check = now + 2
        if self.closing and all(
            r.process.poll() is not None for r in self.runs.values()
        ):
            self.root.destroy()
            return
        self.after_id = self.root.after(500, self.poll)

    def close(self):
        active = [n for n, r in self.runs.items() if r.process.poll() is None]
        if active and all(isinstance(self.runs[n], StormRun) for n in active):
            if messagebox.askyesno(
                "Close display?",
                "Close the display and keep the armed storm recording?",
                parent=self.root,
            ):
                self.root.after_cancel(self.after_id)
                self.root.destroy()
            return
        if active:
            if not self.closing and messagebox.askyesno(
                "Stop and close?",
                "Stop the active recordings, finish writing their events and close the console?",
                default="no",
                parent=self.root,
            ):
                self.closing = True
                for name in active:
                    self.stop(name)
        else:
            if self.after_id:
                self.root.after_cancel(self.after_id)
            self.root.destroy()


def review_only(directory):
    root = tk.Tk(className=DISPLAY_NAME)
    root.title("FulgurSpec | Saved events")
    root.geometry("1150x760")
    pref = appearance.read_preference(appearance.preference_path())
    palette = {"Light": appearance.LIGHT, "Dark": appearance.DARK}.get(
        pref
    ) or appearance.system_palette(root)
    appearance.apply_widgets(root, palette)
    pane = ReviewPane(root, palette)
    pane.pack(fill="both", expand=True)
    pane.open_run(directory)

    def refresh():
        pane.refresh()
        root.after(2000, refresh)

    root.after(2000, refresh)
    root.mainloop()


def main(*, monitor=None, meteor=False):
    if sys.platform == "win32":
        # Give the station its own taskbar identity when launched through Python.
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID("FulgurSpec.Station")
    root = tk.Tk(className=DISPLAY_NAME)
    console = Console(root, monitor=monitor)
    if meteor and not console.runs:
        console.profile.set("Meteor")
        console.apply_profile()
    root.mainloop()


if __name__ == "__main__":
    main()
