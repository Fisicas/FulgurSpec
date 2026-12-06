"""Read-only station software and storage check. Does not load a device driver or enumerate USB."""

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import sys

from . import DISPLAY_NAME, __version__
from .station_paths import usb_dependencies


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("backend", choices=["maya", "usb650", "replay"])
    p.add_argument("--disk", type=Path, default=Path.cwd())
    p.add_argument("--hours", type=float, default=10.0)
    a = p.parse_args(argv)
    if not 0 < a.hours <= 168:
        p.error("Enter a duration greater than zero and at most 168 hours")
    checks = {
        name: importlib.util.find_spec(name) is not None
        for name in ("numpy", "h5py", "matplotlib", "tkinter")
    }
    checks["Pillow ImageTk"] = (
        importlib.util.find_spec("PIL") is not None
        and importlib.util.find_spec("PIL.ImageTk") is not None
    )
    if a.backend == "maya":
        sdk = Path(
            os.environ.get(
                "OCEANDIRECT_HOME", r"C:\Program Files\Ocean Optics\OceanDirect SDK"
            )
        )
        checks["OceanDirect Python bindings on path or in SDK"] = (
            importlib.util.find_spec("oceandirect") is not None
            or (sdk / "Python" / "oceandirect").is_dir()
        )
        if os.name == "nt":
            checks["OceanDirect Windows native library in SDK"] = any(
                (sdk / "lib").glob("*OceanDirect*.dll")
            )
    if a.backend == "usb650":
        deps = usb_dependencies()
        if deps.is_dir():
            sys.path.append(str(deps))
        for name in ("seabreeze", "usb", "libusb_package"):
            checks[name] = importlib.util.find_spec(name) is not None
        from importlib.metadata import version, PackageNotFoundError

        try:
            checks["seabreeze 2.11.0"] = version("seabreeze") == "2.11.0"
        except PackageNotFoundError:
            checks["seabreeze 2.11.0"] = False
    print(f"{DISPLAY_NAME} {__version__} station check")
    print("Python", sys.executable)
    for name, okay in checks.items():
        print(f"{'FOUND' if okay else 'MISSING'}  {name}")
    existing = a.disk.resolve()
    while not existing.exists():
        existing = existing.parent
    free = shutil.disk_usage(existing).free / 1e9
    pixel_bytes = 4096 if a.backend == "usb650" else 2068 * 8
    estimate = a.hours * 3600 * 20 * (pixel_bytes + 40) / 1e9
    print(
        f"{free:.1f} GB free on {existing.anchor}. At 20 scans/s for {a.hours:g} h, "
        f"budget about {estimate:.1f} GB for this station's scratch alone, plus events and indices."
    )
    print(
        "Physical serial access, measured cadence, clock agreement and free-space margin require a station check."
    )
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
