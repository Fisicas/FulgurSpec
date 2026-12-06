from hashlib import sha256
import importlib
import os
from pathlib import Path
import subprocess
import sys

import pytest

from fulgurspec import DISPLAY_NAME, __version__, appearance, hardware
from fulgurspec.station_paths import usb_dependencies


def test_public_and_legacy_entry_points():
    root = Path(__file__).resolve().parents[1]
    for name in ("fulgurspec", "lightningkeeper"):
        version = subprocess.check_output(
            [sys.executable, "-B", "-m", name, "--version"], cwd=root, text=True
        )
        assert version.strip() == f"{DISPLAY_NAME} {__version__}"
    for name in (
        "detector",
        "hardware",
        "acquire",
        "pair",
        "glm",
        "thunder",
        "preflight",
    ):
        assert importlib.import_module(
            f"lightningkeeper.{name}"
        ) is importlib.import_module(f"fulgurspec.{name}")


def test_preference_carries_forward_and_saves_under_new_name(tmp_path, monkeypatch):
    for variable in ("LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(variable, str(tmp_path))
    path = appearance.preference_path()
    assert path == tmp_path / "FulgurSpec" / "appearance.txt"
    previous = tmp_path / "LightningKeeper" / "appearance.txt"
    appearance.save_preference(previous, "Dark")
    assert appearance.read_preference(path) == "Dark"
    appearance.save_preference(path, "Light")
    assert appearance.read_preference(path) == "Light"
    assert appearance.read_preference(previous) == "Dark"


def test_new_and_old_recorders_cannot_acquire_the_same_serial(tmp_path, monkeypatch):
    legacy = tmp_path / "older"
    current = tmp_path / "current"
    monkeypatch.setenv("LIGHTNINGKEEPER_HOME", str(legacy))
    monkeypatch.setenv("FULGURSPEC_HOME", str(current))
    serial = "serial-1"
    filename = sha256(serial.encode()).hexdigest() + ".lock"
    relative = Path("locks") / filename
    old_lock = legacy / relative
    old_lock.parent.mkdir(parents=True)
    old_lock.write_bytes(b"0")
    # This is the previous station's original byte lock and file layout.
    with old_lock.open("r+b") as owner:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(owner.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="holds serial-1"):
            with hardware.serial_lock(serial):
                pytest.fail("Acquired a serial held by a previous station")
    with hardware.serial_lock(serial):
        assert (current / relative).is_file()
        with pytest.raises(RuntimeError, match="holds SERIAL-1"):
            with hardware.serial_lock(serial.upper()):
                pytest.fail("Acquired a serial held by the current station")


def test_usb_path_uses_station_override_with_earlier_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("FULGURSPEC_USB_DEPS", raising=False)
    monkeypatch.setenv("LIGHTNINGKEEPER_USB_DEPS", str(tmp_path / "old"))
    assert usb_dependencies() == tmp_path / "old"
    monkeypatch.setenv("FULGURSPEC_USB_DEPS", str(tmp_path / "current"))
    assert usb_dependencies() == tmp_path / "current"
