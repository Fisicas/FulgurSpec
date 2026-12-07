import json
from pathlib import Path
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import MagicMock

import h5py
import numpy as np
import pytest

from fulgurspec import acquire, hardware
from fulgurspec.hardware_profile import station_profile
from fulgurspec.station_clock import _ntp_stamp, _unix_seconds


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_usb650_unpack_and_sync():
    original = np.arange(2048, dtype=np.uint16) * 2
    blocks = original.reshape(32, 64)
    low = (blocks & 255).astype(np.uint8)
    high = (blocks >> 8).astype(np.uint8) | 0xB0
    packet = np.column_stack((low, high)).tobytes() + b"\x69"
    np.testing.assert_array_equal(hardware.decode_usb650(packet), original)
    for broken in [packet[:-1], packet[:-1] + b"\x00"]:
        with pytest.raises(ValueError):
            hardware.decode_usb650(broken)


def test_maya_uses_verified_serial_before_configuration(monkeypatch, tmp_path):
    wrong = MagicMock()
    wrong.get_serial_number.return_value = "OTHER"
    right = MagicMock()
    expected = {
        "serial_number": "TEST-123",
        "model": "MayaPro2000",
        "minimum_integration_time": 7200,
        "maximum_integration_time": 10000000,
        "integration_time": 50000,
        "max_intensity": 64000,
        "scans_to_average": 1,
        "boxcar_width": 0,
        "electric_dark_correction_usage": True,
        "nonlinearity_correction_usage": True,
        "wavelengths": np.arange(510.0, 800.0),
        "formatted_spectrum": np.ones(290),
    }
    for name, value in expected.items():
        getattr(right, "get_" + name).return_value = value
    api = MagicMock()
    api.get_api_version_numbers.return_value = (3, 1, 4)
    api.get_device_ids.return_value = [9, 20]
    api.open_device.side_effect = [wrong, right]
    monkeypatch.setenv("OCEANDIRECT_HOME", str(tmp_path))
    monkeypatch.setitem(hardware.sys.modules, "oceandirect", SimpleNamespace())
    monkeypatch.setitem(
        hardware.sys.modules,
        "oceandirect.OceanDirectAPI",
        SimpleNamespace(OceanDirectAPI=lambda: api),
    )
    with ExitStack() as stack:
        selected = hardware._maya(stack, "TEST-123", 50000)
        assert selected.read().shape == (290,)
        assert selected.metadata["native_max_counts"] == 64000
        assert selected.metadata["saturation_counts"] == 60000
        wrong.set_integration_time.assert_not_called()
        right.set_integration_time.assert_called_once_with(50000)
        api.close_device.assert_called_once_with(9)
    assert [call.args[0] for call in api.close_device.call_args_list] == [9, 20]
    api.shutdown.assert_called_once()


def test_active_lightkeeper_owner_prevents_vendor_call(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTKEEPER_HOME", str(tmp_path / "LightKeeper"))
    monkeypatch.setenv("LIGHTNINGKEEPER_HOME", str(tmp_path / "locks"))
    folder = tmp_path / "LightKeeper" / "recorders"
    folder.mkdir(parents=True)
    (folder / "MAYA.json").write_text(json.dumps({"pid": 12345, "serial": "MAYA"}))
    monkeypatch.setattr(hardware, "_pid_alive", lambda pid: pid == 12345)
    monkeypatch.setattr(
        hardware, "_maya", lambda *args: pytest.fail("vendor API was accessed")
    )
    with pytest.raises(RuntimeError, match="LightKeeper still owns"):
        with hardware.open_device("maya", "MAYA", 50000):
            pass


@pytest.mark.parametrize("backend,n", [("maya", 26), ("usb650", 142)])
def test_profiles_only_on_exact_factory_axis(backend, n):
    path = EXAMPLES / (backend + "_event50.npz")
    with np.load(path) as z:
        native = z["wavelength_nm_device"]
        axis, good, info = station_profile(backend, native)
        np.testing.assert_array_equal(axis, z["wavelength_nm"])
        assert (~good).sum() == n and info["profile_excluded_pixels"] == n
        different = native + 0.001
        fallback, good, info = station_profile(backend, different)
        np.testing.assert_array_equal(fallback, different)
        assert good.all()
        with pytest.raises(ValueError, match="fingerprint"):
            station_profile(backend, different, path)


def test_replay_cli_preserves_all_timestamps_and_samples(tmp_path):
    source = EXAMPLES / "usb650_event50.npz"
    run = tmp_path / "station"
    assert (
        acquire.main(
            [
                "--backend",
                "replay",
                "--replay-file",
                str(source),
                "--output",
                str(run),
                "--spool",
                "--queue-frames",
                "1",
            ]
        )
        == 0
    )
    status = json.loads((run / "status.json").read_text())
    with np.load(source) as z, h5py.File(run / "scratch.h5") as scratch:
        np.testing.assert_array_equal(scratch["counts"][:], z["counts"])
        np.testing.assert_array_equal(scratch["frames"]["utc_ns"], z["utc_ns"])
        assert status["frames"] == len(z["utc_ns"]) and status["dropped"] == 0
        assert status["utc_ns"] == int(z["utc_ns"][-1])
    assert status["events"] > 0 and status["state"] == "stopped"


def test_simulated_worker_stops_and_flushes(tmp_path):
    out = tmp_path / "station"
    assert (
        acquire.main(
            [
                "--backend",
                "sim",
                "--output",
                str(out),
                "--duration-s",
                ".15",
                "--integration-ms",
                "10",
            ]
        )
        == 0
    )
    status = json.loads((out / "status.json").read_text())
    assert (
        status["frames"] > 0
        and status["reconnections"] == 0
        and status["state"] == "stopped"
    )
    with h5py.File(out / "session.h5") as f:
        assert f.attrs["closed_cleanly"] and len(f["frames"]) == status["frames"]
    assert (out / "wavelength_nm_device.npy").is_file()
    assert not (out / "scratch.h5").exists()


def test_read_failure_reserves_sequence_and_reconnects(tmp_path, monkeypatch):
    calls = []

    def read():
        calls.append(1)
        if len(calls) == 2:
            raise IOError("USB interrupted")
        return np.ones(8)

    dev = hardware.Device(np.arange(8), {"integration_us": 50000}, read)
    status = {"reconnections": 0, "transport_errors": 0}
    monkeypatch.setattr(acquire.time, "sleep", lambda seconds: None)
    stream = acquire._live_frames(dev, lambda: dev, tmp_path, status, tmp_path / "stop")
    assert next(stream).seq == 0 and next(stream).seq == 2
    assert status["reconnections"] == 1 and status["transport_errors"] == 1
    assert json.loads((tmp_path / "transport.jsonl").read_text())["next_seq"] == 2


@pytest.mark.parametrize("utc_seconds", [1796490000.125, 2208988800.125])
def test_sntp_timestamp_era(utc_seconds):
    packet = _ntp_stamp(round(utc_seconds * 1e9))
    assert abs(_unix_seconds(packet, utc_seconds) - utc_seconds) < 1e-6

def test_covered_reference_and_uncover_gate(tmp_path, monkeypatch):
    import threading
    import time

    run = tmp_path / "dark-test"
    result = []
    worker = threading.Thread(target=lambda: result.append(acquire.main([
        "--backend", "sim", "--serial", "SIM-DARK", "--integration-ms", "10",
        "--output", str(run), "--covered-dark", "--duration-s", "5.6",
    ])), daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if (run / "covered_dark.npz").exists():
                status = json.loads((run / "status.json").read_text())
                if status["state"] == "awaiting uncover":
                    break
            time.sleep(0.05)
        else:
            pytest.fail("Recorder never reached the uncover gate")
        assert status["frames"] == status["reads"] == 0
        (run / "uncovered.confirmed").touch()
        worker.join(15)
        assert result == [0]
        with np.load(run / "covered_dark.npz") as ref:
            dark = ref["median_counts"]
            assert len(ref["utc_ns"]) == len(ref["raw_counts"]) == 32
            np.testing.assert_array_equal(np.median(ref["raw_counts"], axis=0), dark)
        with h5py.File(next((run / "events").glob("*.h5"))) as event:
            np.testing.assert_array_equal(event["covered_dark_counts"][:], dark)
            np.testing.assert_allclose(event["raw_counts"][:] - event["background_counts"][:],
                                       event["excess_counts"][:])
        assert json.loads((run / "status.json").read_text())["dark_corrected_preview"]
    finally:
        if worker.is_alive() and run.exists():
            (run / "stop.request").touch()
            worker.join(5)
