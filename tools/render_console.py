"""Capture the Windows console using the bundled Maya replay or local simulation."""

import argparse
import os
import sys
import tempfile
import time
import tkinter as tk
from ctypes import (
    Structure,
    byref,
    c_int,
    c_long,
    c_short,
    c_uint,
    c_void_p,
    create_string_buffer,
    sizeof,
)
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class BitmapHeader(Structure):
    _fields_ = [
        ("size", c_uint),
        ("width", c_long),
        ("height", c_long),
        ("planes", c_short),
        ("bits", c_short),
        ("compression", c_uint),
        ("size_image", c_uint),
        ("x_ppm", c_long),
        ("y_ppm", c_long),
        ("colors", c_uint),
        ("important", c_uint),
    ]


def capture_client(hwnd, width, height):
    from ctypes import windll

    user, gdi = windll.user32, windll.gdi32
    user.GetDC.argtypes = [c_void_p]
    user.GetDC.restype = c_void_p
    user.ReleaseDC.argtypes = [c_void_p, c_void_p]
    user.PrintWindow.argtypes = [c_void_p, c_void_p, c_uint]
    gdi.CreateCompatibleDC.argtypes = [c_void_p]
    gdi.CreateCompatibleDC.restype = c_void_p
    gdi.CreateCompatibleBitmap.argtypes = [c_void_p, c_int, c_int]
    gdi.CreateCompatibleBitmap.restype = c_void_p
    gdi.SelectObject.argtypes = [c_void_p, c_void_p]
    gdi.SelectObject.restype = c_void_p
    gdi.GetDIBits.argtypes = [
        c_void_p,
        c_void_p,
        c_uint,
        c_uint,
        c_void_p,
        c_void_p,
        c_uint,
    ]
    gdi.DeleteObject.argtypes = [c_void_p]
    gdi.DeleteDC.argtypes = [c_void_p]
    dc = user.GetDC(hwnd)
    target = gdi.CreateCompatibleDC(dc)
    bmp = gdi.CreateCompatibleBitmap(dc, width, height)
    old = gdi.SelectObject(target, bmp)
    try:
        if not user.PrintWindow(hwnd, target, 3):
            raise RuntimeError("PrintWindow could not render the Tk client")
        header = BitmapHeader(
            sizeof(BitmapHeader),
            width,
            -height,
            1,
            32,
            0,
            width * height * 4,
            0,
            0,
            0,
            0,
        )
        pixels = create_string_buffer(width * height * 4)
        gdi.SelectObject(target, old)
        if gdi.GetDIBits(dc, bmp, 0, height, pixels, byref(header), 0) != height:
            raise RuntimeError("Could not read the rendered bitmap")
        return Image.frombytes("RGB", (width, height), pixels.raw, "raw", "BGRX")
    finally:
        gdi.SelectObject(target, old)
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(target)
        user.ReleaseDC(hwnd, dc)


def main():
    from lightningkeeper.detector import Frame
    from lightningkeeper.gui import Console
    from lightningkeeper.storage import Recorder

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--appearance",
        choices=("system", "light", "dark", "compare"),
        default="system",
        help="Capture a particular appearance or place Light and Dark side by side.",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="Show the live Record page with two simulators",
    )
    args = parser.parse_args()
    args.output = args.output.resolve()
    if sys.platform != "win32":
        parser.error("Native Windows Tk is required for this screenshot tool")
    if args.output.exists():
        parser.error("Choose a new output filename")
    if args.record and args.appearance == "compare":
        parser.error("Compare appearances on the fixed recorded event.")
    # Temporary input and output products for replay are local to this process.
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".qa-screenshot-") as temp:
        run = Path(temp) / "Maya2000Pro · December 4 event 50"
        with np.load(ROOT / "examples" / "maya_event50.npz") as data:
            times = data["utc_ns"]
            meta = {
                "serial": "example-maya",
                "saturation_counts": float(data["saturation_counts"]),
            }
            with Recorder(
                run, data["wavelength_nm"], meta, valid_mask=data["valid_mask"]
            ) as rec:
                for i, (t, c) in enumerate(zip(times, data["counts"])):
                    rec.push(
                        Frame(i, int(t), int(t - times[0]), int(data["exposure_us"]), c)
                    )
        root = tk.Tk()
        original_directory = Path.cwd()
        app = None
        try:
            root.geometry("1280x840+2800+100")
            app = Console(root, appearance_path=Path(temp) / "appearance.txt")
            root.geometry("1280x840+2800+100")
            if args.appearance != "compare":
                app.appearance.set(args.appearance.title())
            if args.record:
                os.chdir(temp)
                app.base.set("storm-recordings")
                app.station.set("Simulation")
                for channel in app.channels:
                    app.start(channel)
                app.selected.set("Maya2000Pro")
                deadline = time.monotonic() + 19
                while time.monotonic() < deadline:
                    root.update()
                    status = app.last_status.get("Maya2000Pro", {})
                    if status.get("events", 0) > 0 and status.get("score", 0.0) >= 8:
                        break
                    time.sleep(0.015)
                app.live.draw()
            else:
                app.tabs.select(app.review)
                app.review.open_run(run)
                app.review.region.set("630–945 nm")
                app.review.redraw()
                app.review.canvas.draw()

            def capture():
                root.update()
                root.update_idletasks()
                return capture_client(
                    root.winfo_id(), root.winfo_width(), root.winfo_height()
                )

            if args.appearance == "compare":
                captures = []
                for mode in ("Light", "Dark"):
                    app.appearance.set(mode)
                    app.review.canvas.draw()
                    captures.append(capture())
                width, height = captures[0].size
                image = Image.new("RGB", (2 * width, height))
                for index, pane in enumerate(captures):
                    image.paste(pane, (width * index, 0))
            else:
                image = capture()
            args.output.parent.mkdir(exist_ok=True, parents=True)
            with args.output.open("xb") as dest:
                image.save(dest, format="PNG")
        finally:
            if args.record and app is not None:
                for name, active in app.runs.items():
                    app.stop(name)
                    active.process.wait(timeout=15)
            os.chdir(original_directory)
            root.destroy()


if __name__ == "__main__":
    main()
