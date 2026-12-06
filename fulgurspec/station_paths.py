"""Station paths shared by preflight and the hardware adapter."""

import os
from pathlib import Path


def usb_dependencies() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return Path(
        os.environ.get("FULGURSPEC_USB_DEPS")
        or os.environ.get("LIGHTNINGKEEPER_USB_DEPS")
        or local / "LightKeeper" / "deps"
    )
