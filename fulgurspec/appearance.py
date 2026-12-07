"""Application colors and the station-local appearance preference."""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk
from . import DISPLAY_NAME


MODES = ("System", "Light", "Dark")
PERSISTENCE = ("Off", *(f"{n} s" for n in range(1, 11)))


@dataclass(frozen=True)
class Palette:
    surface: str
    field: str
    control: str
    hover: str
    border: str
    text: str
    muted: str
    disabled: str
    accent: str
    secondary: str
    selection: str
    on_selection: str


LIGHT = Palette(
    surface="#f0f4f6",
    field="#ffffff",
    control="#e2eaee",
    hover="#d2e2e8",
    border="#889da7",
    text="#193441",
    muted="#445f6b",
    disabled="#586f79",
    accent="#00767b",
    secondary="#a4570f",
    selection="#14646e",
    on_selection="#ffffff",
)
DARK = Palette(
    surface="#151e25",
    field="#10171d",
    control="#23313a",
    hover="#344750",
    border="#556b75",
    text="#e4eff2",
    muted="#abc1c9",
    disabled="#8ca0a8",
    accent="#6edce2",
    secondary="#f5bc70",
    selection="#85d7df",
    on_selection="#102b32",
)


def preference_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / DISPLAY_NAME / "appearance.txt"


def read_preference(path: Path) -> str:
    # Pick up a previous station's choice until the user chooses a new one.
    if path == preference_path() and not path.exists():
        path = path.parent.parent / "LightningKeeper" / path.name
    try:
        mode = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "System"
    return mode if mode in MODES else "System"


def save_preference(path: Path, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"Unknown appearance: {mode}")
    _save_value(path, mode)


def read_persistence(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "1 s"
    return value if value in PERSISTENCE else "1 s"


def save_persistence(path: Path, value: str) -> None:
    if value not in PERSISTENCE:
        raise ValueError(f"Unknown trace persistence: {value}")
    _save_value(path, value)


def _save_value(path: Path, mode: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as dest:
            dest.write(mode + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def system_palette(root: tk.Tk) -> Palette:
    if sys.platform == "win32":
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as settings:
                light, _ = winreg.QueryValueEx(settings, "AppsUseLightTheme")
            return LIGHT if light else DARK
        except OSError:
            pass
    if sys.platform == "darwin":
        try:
            dark = root.tk.call("tk::unsupported::MacWindowStyle", "isdark", ".")
            return DARK if root.tk.getboolean(dark) else LIGHT
        except tk.TclError:
            pass
    # Read the native window color where Tk exposes one. Older Tk installations
    # on X11 expose the background from their option database at window creation.
    try:
        color = (
            "SystemWindow"
            if sys.platform == "win32"
            else root.configure("background")[3]
        )
        red, green, blue = root.winfo_rgb(color)
        return DARK if 0.213 * red + 0.715 * green + 0.072 * blue < 32768 else LIGHT
    except tk.TclError:
        return LIGHT


def set_titlebar(window, dark):
    """Ask Windows DWM to match the application-owned window's caption."""
    if sys.platform != "win32" or not window.winfo_ismapped():
        return
    from ctypes import wintypes

    try:
        get_ancestor = ctypes.windll.user32.GetAncestor
        get_ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
        get_ancestor.restype = wintypes.HWND
        hwnd = get_ancestor(window.winfo_id(), 2)  # GA_ROOT: Tk's outer window
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = (
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        value = wintypes.BOOL(dark)
        for attribute in (20, 19):  # Windows 10 builds before 20H1 used 19.
            if (
                set_attribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
                == 0
            ):
                break
    except (OSError, AttributeError):
        pass


def apply_widgets(root, p):
    style = ttk.Style(root)
    # The native Windows ttk theme paints several fields independently of their
    # configured colors. Clam exposes each surface in both modes.
    if style.theme_use() != "clam":
        style.theme_use("clam")
    root.configure(background=p.surface)
    style.configure(
        ".",
        background=p.surface,
        foreground=p.text,
        fieldbackground=p.field,
        bordercolor=p.border,
        lightcolor=p.surface,
        darkcolor=p.border,
        troughcolor=p.field,
        arrowcolor=p.text,
        focuscolor=p.accent,
        selectbackground=p.selection,
        selectforeground=p.on_selection,
    )
    style.map(
        ".",
        background=[("disabled", p.surface), ("active", p.hover)],
        foreground=[("disabled", p.disabled)],
        selectbackground=[("!focus", p.selection)],
        selectforeground=[("!focus", p.on_selection)],
    )
    style.configure("Strong.TLabel", font=("Segoe UI", 10, "bold"))
    style.configure("Muted.TLabel", foreground=p.muted)
    style.configure("Title.TLabel", font=("Segoe UI", 17, "bold"))
    style.configure("Clock.TLabel", font=("Consolas", 10))
    button_bg = [("disabled", p.surface), ("pressed", p.border), ("active", p.hover)]
    style.configure("TButton", background=p.control, padding=(6, 4))
    style.map(
        "TButton",
        background=button_bg,
        bordercolor=[("focus", p.accent)],
        lightcolor=[("pressed", p.border)],
        darkcolor=[("pressed", p.border)],
    )
    style.configure(
        "TCheckbutton",
        indicatorbackground=p.field,
        indicatorforeground=p.text,
        upperbordercolor=p.border,
        lowerbordercolor=p.border,
    )
    style.map(
        "TCheckbutton",
        indicatorbackground=[("disabled", p.control), ("pressed", p.hover)],
    )
    for name in ("TEntry", "TCombobox"):
        style.configure(
            name, background=p.control, fieldbackground=p.field, insertcolor=p.text
        )
        style.map(
            name,
            background=button_bg,
            foreground=[("disabled", p.disabled), ("!disabled", p.text)],
            fieldbackground=[("disabled", p.control), ("!disabled", p.field)],
            bordercolor=[("focus", p.accent)],
            lightcolor=[("focus", p.accent)],
            arrowcolor=[("disabled", p.disabled)],
        )
    style.map(
        "TNotebook.Tab",
        background=[("selected", p.surface), ("active", p.hover), ("", p.control)],
        lightcolor=[("selected", p.accent), ("", p.border)],
    )
    for name in ("TScrollbar", "TScale"):
        style.configure(name, background=p.control)
        style.map(name, background=[("pressed", p.accent), ("active", p.hover)])

    list_colors = dict(
        background=p.field,
        foreground=p.text,
        selectBackground=p.selection,
        selectForeground=p.on_selection,
        highlightBackground=p.border,
        highlightColor=p.accent,
    )
    for option, color in list_colors.items():
        root.option_add(f"*Listbox.{option}", color)

    # Tk creates combobox popup listboxes internally and caches them across
    # openings. Update those already created as well as the saved-event list.
    def recolor(path):
        cls = root.tk.call("winfo", "class", path)
        if cls == "Listbox":
            for option, color in list_colors.items():
                root.tk.call(path, "configure", "-" + option.lower(), color)
        for child in root.tk.splitlist(root.tk.call("winfo", "children", path)):
            recolor(child)

    recolor(".")
