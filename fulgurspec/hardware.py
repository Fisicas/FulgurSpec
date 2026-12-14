"""Station-local device access. Importing this module never enumerates hardware."""

from __future__ import annotations

import ctypes
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time
from typing import Callable

import numpy as np

from .station_paths import usb_dependencies


@dataclass
class Device:
    wavelength_nm: np.ndarray
    metadata: dict
    read: Callable[[], np.ndarray]


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(..., 0) on Windows can terminate the recorder.
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5  # Access denied is a live owner.
        try:
            return kernel.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def check_lightkeeper_owner(serial: str) -> None:
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    directory = Path(os.environ.get("LIGHTKEEPER_HOME", local / "LightKeeper"))
    safe_serial = "".join(c if c.isalnum() or c in "-_" else "_" for c in serial)
    record = directory / "recorders" / (safe_serial + ".json")
    if not record.exists():
        return
    info = json.loads(record.read_text(encoding="utf-8-sig"))
    if info.get("serial") == serial and _pid_alive(int(info["pid"])):
        raise RuntimeError(
            f"LightKeeper still owns {serial}. Use its Interrupt / resume later action "
            "and disconnect the device before starting this station."
        )


@contextmanager
def serial_lock(serial: str):
    """Take the FulgurSpec and earlier station locks for this serial on this host."""
    directory = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "state"))
    previous_home = os.environ.get("LIGHTNINGKEEPER_HOME")
    previous = Path(previous_home or directory / "LightningKeeper").resolve()
    current = Path(
        os.environ.get("FULGURSPEC_HOME") or previous_home or directory / "FulgurSpec"
    ).resolve()
    filename = sha256(serial.casefold().encode()).hexdigest() + ".lock"
    with ExitStack() as stack:
        for home in dict.fromkeys((previous, current)):
            locks = home / "locks"
            locks.mkdir(parents=True, exist_ok=True)
            stack.enter_context(_lock_serial_file(locks / filename, serial))
        yield


@contextmanager
def _lock_serial_file(path, serial):
    with path.open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"Another recording process holds {serial}") from exc
        yield


def _validate_axis(wavelengths):
    axis = np.asarray(wavelengths, dtype=np.float64)
    if (
        axis.ndim != 1
        or axis.size < 2
        or not np.isfinite(axis).all()
        or not (np.diff(axis) > 0).all()
    ):
        raise ValueError("Expected a finite, increasing device wavelength axis")
    return axis


def _maya(stack, serial, integration_us):
    root = Path(
        os.environ.get(
            "OCEANDIRECT_HOME", r"C:\Program Files\Ocean Optics\OceanDirect SDK"
        )
    )
    if (root / "Python").is_dir():
        sys.path.insert(0, str(root / "Python"))
    if os.name == "nt" and (root / "lib").is_dir():
        stack.enter_context(os.add_dll_directory(str(root / "lib")))
    from oceandirect.OceanDirectAPI import OceanDirectAPI

    api = OceanDirectAPI()
    stack.callback(api.shutdown)
    api.find_usb_devices()
    for device_id in api.get_device_ids():
        device = api.open_device(int(device_id))
        with ExitStack() as candidate:
            candidate.callback(api.close_device, int(device_id))
            if str(device.get_serial_number()) != serial:
                continue
            model = str(device.get_model())
            if "maya" not in model.lower():
                raise ValueError(f"{serial} reports model {model}, expected Maya")
            lower = max(8000, int(device.get_minimum_integration_time()))
            upper = int(device.get_maximum_integration_time())
            if not lower <= integration_us <= upper:
                raise ValueError(
                    f"Maya integration must be {lower}–{upper} microseconds"
                )
            device.set_trigger_mode(0)
            device.set_scans_to_average(1)
            device.set_boxcar_width(0)
            device.set_electric_dark_correction_usage(True)
            device.set_nonlinearity_correction_usage(True)
            device.set_integration_time(integration_us)
            actual = int(device.get_integration_time())
            avg, box = (
                int(device.get_scans_to_average()),
                int(device.get_boxcar_width()),
            )
            if actual != integration_us or avg != 1 or box != 0:
                raise RuntimeError(
                    f"Unexpected device settings: {actual} µs, {avg} scans averaged, boxcar {box}"
                )
            axis = _validate_axis(device.get_wavelengths())
            ceiling = float(device.get_max_intensity())
            metadata = dict(
                backend="OceanDirect",
                serial=serial,
                model=model,
                api_version=".".join(map(str, api.get_api_version_numbers())),
                requested_integration_us=integration_us,
                integration_us=actual,
                native_max_counts=ceiling,
                saturation_counts=min(60000, ceiling),
                boxcar=box,
                scans_to_average_device=avg,
                electric_dark_correction=bool(
                    device.get_electric_dark_correction_usage()
                ),
                nonlinearity_correction=bool(
                    device.get_nonlinearity_correction_usage()
                ),
                counts_source="OceanDirect formatted spectrum",
                wavelength_source="OceanDirect device wavelength axis",
            )
            stack.enter_context(candidate.pop_all())
            return Device(
                axis,
                metadata,
                lambda: np.asarray(device.get_formatted_spectrum(), dtype=float),
            )
    raise RuntimeError(f"OceanDirect could not find Maya serial {serial}")


def decode_usb650(packet):
    """Decode the native 12-bit samples in a USB650 spectrum reply."""
    if len(packet) != 4097 or packet[-1] != 0x69:
        raise ValueError(f"Incomplete or invalid USB650 frame ({len(packet)} bytes)")
    blocks = np.frombuffer(packet, dtype=np.uint8, count=4096).reshape(32, 128)
    low = blocks[:, :64].astype(np.uint16)
    high = blocks[:, 64:].astype(np.uint16) & 15
    return ((high << 8) | low).ravel()


def _usb650(stack, serial, integration_us):
    # The pyseabreeze API used below is pinned to 2.11.0. Access only the USB650
    # PID. Generic discovery can open other spectrometers on the same host.
    # A LightKeeper installation may already have its pinned USB adapter packages
    # in this local directory. Environment packages take precedence.
    deps = usb_dependencies()
    if deps.is_dir() and str(deps) not in sys.path:
        sys.path.append(str(deps))
    import libusb_package
    import seabreeze
    import usb.core
    from seabreeze.pyseabreeze.api import _seabreeze_device_factory
    from seabreeze.pyseabreeze.transport import (
        USBTransportHandle,
        _pyusb_backend_instances,
    )

    if seabreeze.__version__ != "2.11.0":
        raise RuntimeError("The USB650 packet adapter requires seabreeze==2.11.0")
    if not 3000 <= integration_us <= 60_000_000 or integration_us % 1000:
        raise ValueError("USB650 requires whole milliseconds from 3 to 60,000 ms")
    if os.name == "nt":
        stack.enter_context(
            os.add_dll_directory(str(Path(libusb_package.__file__).parent))
        )
    backend = libusb_package.get_libusb1_backend()
    if backend is None:
        raise RuntimeError(
            "libusb could not initialize; check USB650 WinUSB/libusb setup"
        )
    _pyusb_backend_instances["libusb1"] = backend
    # Filter before constructing any SeaBreeze handles. In 2.11.0 even
    # discarding an unused USBTransportHandle can reset its USB device.
    targets = usb.core.find(
        find_all=True, idVendor=0x2457, idProduct=0x1014, backend=backend
    )
    for usb_device in targets:
        device = _seabreeze_device_factory(USBTransportHandle(usb_device))
        with ExitStack() as candidate:
            candidate.callback(device.close)
            device.open()
            if str(device.serial_number) != serial:
                continue
            spectrometer = device.f.spectrometer
            protocol = spectrometer.protocol
            # Consume any trailing packet on THIS opened endpoint before starting.
            for _ in range(16):
                try:
                    protocol.transport.read(
                        size=8192, timeout_ms=100, mode="high_speed"
                    )
                except usb.core.USBTimeoutError:
                    break
            else:
                raise RuntimeError("USB650 input did not become idle")
            axis = _validate_axis(spectrometer.get_wavelengths())
            if len(axis) != 2048:
                raise RuntimeError(
                    f"USB650 returned {len(axis)} wavelengths; expected 2048"
                )
            spectrometer.set_trigger_mode(0)
            spectrometer.set_integration_time_micros(integration_us)

            def read():
                protocol.send(0x09)
                packet = protocol.transport.read(
                    size=8192,
                    timeout_ms=integration_us // 1000 + 2000,
                    mode="high_speed",
                )
                return decode_usb650(packet)

            metadata = dict(
                backend="pyseabreeze/libusb1",
                api_version=seabreeze.__version__,
                model="USB650",
                serial=serial,
                requested_integration_us=integration_us,
                integration_us=integration_us,
                integration_readback=False,
                native_max_counts=4095,
                saturation_counts=4095 * 60000 / 65535,
                electric_dark_correction=False,
                nonlinearity_correction=False,
                scans_to_average_device=1,
                boxcar=0,
                counts_source="USB650 native 12-bit packet",
                wavelength_source="USB650 EEPROM",
            )
            stack.enter_context(candidate.pop_all())
            return Device(axis, metadata, read)
    raise RuntimeError(f"Could not find USB650 serial {serial} using libusb")


def _sim(serial, integration_us, meteor=False):
    if integration_us <= 0:
        raise ValueError("Integration must be positive")
    axis = np.linspace(340.0, 1000.0, 2048)
    rng = np.random.default_rng(1024)
    strengths = [
        (500.5, 0.20),
        (656.3, 0.39),
        (746.8, 0.44),
        (777.4, 1.0),
        (821.7, 0.4),
        (844.6, 0.72),
        (868.2, 0.36),
    ]
    if meteor:
        strengths = [
            (516.73, 0.4),
            (517.27, 0.6),
            (518.36, 1.0),
            (589.00, 0.7),
            (589.59, 0.5),
            (526.95, 0.4),
        ]
    emission = sum(
        strength * np.exp(-0.5 * ((axis - center) / 0.82) ** 2)
        for center, strength in strengths
    )
    start = time.monotonic()

    def read():
        time.sleep(integration_us / 1e6)
        elapsed = time.monotonic() - start
        phase = elapsed % 10
        background = 120 + 10 * np.sin(axis / 165) + 0.05 * elapsed
        amplitude = 650 * np.exp(-0.5 * ((phase - 5) / 0.05) ** 2)
        amplitude += 450 * np.exp(-0.5 * ((phase - 5.55) / 0.07) ** 2)
        if meteor:
            amplitude = 160 * np.exp(-0.5 * ((phase - 6) / 0.24) ** 2)
        return rng.poisson(background + amplitude * emission).astype(np.float64)

    return Device(
        axis,
        dict(
            backend="sim",
            serial=serial,
            model="simulated spectrometer",
            simulated=True,
            integration_us=integration_us,
            native_max_counts=65535,
            saturation_counts=60000,
            wavelength_source="synthetic",
        ),
        read,
    )


@contextmanager
def open_device(backend, serial, integration_us, *, meteor=False):
    if not serial or not serial.strip():
        raise ValueError("A serial number is required")
    with ExitStack() as stack:
        if backend == "sim":
            yield _sim(serial, integration_us, meteor)
            return
        if backend not in {"maya", "usb650"}:
            raise ValueError(f"Unknown backend {backend}")
        stack.enter_context(serial_lock(serial))
        check_lightkeeper_owner(serial)
        device = (_maya if backend == "maya" else _usb650)(
            stack, serial, integration_us
        )
        yield device
