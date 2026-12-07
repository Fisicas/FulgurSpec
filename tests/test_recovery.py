"""Exercise independent worker/supervisor lifetimes without registering a Windows task."""

import json
import threading
import time
from pathlib import Path
from xml.etree import ElementTree

import h5py
import numpy as np
import pytest

from fulgurspec import acquire, recovery
from fulgurspec.gui import StormRun, start_worker


def until(condition, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = condition()
        if value:
            return value
        time.sleep(0.08)
    raise AssertionError("Timed out awaiting simulated station state")


def state(path):
    try:
        return recovery.read(path)
    except (OSError, ValueError):
        return {}


@pytest.fixture
def storm(tmp_path, monkeypatch):
    if recovery.os.name != "nt":
        pytest.skip("Windows storm scheduler")
    monkeypatch.setenv("FULGURSPEC_HOME", str(tmp_path / "local"))
    disk = tmp_path / "data"
    disk.mkdir()
    # The test exercises the real arm/segment code on a private simulated volume.
    monkeypatch.setattr(recovery, "scheduler", lambda job, install: None)
    monkeypatch.setattr(
        recovery,
        "remember_path",
        lambda path: {"path": str(path), "volume_serial": "TEST"},
    )
    monkeypatch.setattr(recovery, "resolve_path", lambda record: Path(record["path"]))
    with monkeypatch.context() as setup:
        setup.setattr(recovery, "launch", lambda *args: None)
        handle = start_worker(
            disk,
            "Maya2000Pro",
            "Simulation",
            "",
            15,
            True,
            {"station": "QA"},
            {"recovery": True, "storm_hours": "2"},
        )
    assert isinstance(handle, StormRun)
    cfg = handle.config
    # Child processes use a path-based test location rather than the injected volume ID.
    cfg["volume"] = {"path": str(disk)}
    recovery.write(handle.job / "job.json", cfg)
    yield handle
    handle.stop_file.touch(exist_ok=True)


def test_restart_worker_adopt_orphan_and_stop(storm, monkeypatch):
    import os
    import signal

    job = storm.job
    launched = []
    real_launch = recovery.launch

    def track(*args):
        proc = real_launch(*args)
        launched.append(proc)
        return proc

    monkeypatch.setattr(recovery, "launch", track)
    # Launch a real supervisor and kill just that test process after it starts a worker.
    first_super = real_launch("watch", job, "--initial")
    second = None
    try:
        first = storm.directory
        until(lambda: state(first / "status.json").get("frames", 0) > 10)
        supervisor = state(job / "supervisor.json")
        assert supervisor["storm"] == job.name and supervisor["pid"] != os.getpid()
        os.kill(supervisor["pid"], signal.SIGTERM)
        first_super.wait(5)
        second = threading.Thread(target=recovery.watch, args=(job,), daemon=True)
        second.start()
        prior = state(first / "status.json")["frames"]
        until(lambda: state(first / "status.json").get("frames", 0) > prior + 25)
        assert not launched and state(job / "current.json")["index"] == 1
        # Kill only the worker this test launched, using its published PID and job identity.
        owner = state(job / "current.json")
        assert owner["name"] == job.name and owner["pid"] != os.getpid()
        os.kill(owner["pid"], signal.SIGTERM)
        until(lambda: state(job / "current.json").get("index", 0) >= 2)
        storm.update()
        until(lambda: state(storm.directory / "status.json").get("frames", 0) > 8)
        link = state(storm.directory / "segment_link.json")
        assert (
            link["previous_segment"] == job.name
            and link["reported_read_interval_ns"] > 0
        )
        assert (first / "session.h5").is_file() and first != storm.directory
        assert len(launched) == 1
    finally:
        storm.stop_file.touch()
        if first_super.poll() is None:
            first_super.wait(8)
        if second:
            second.join(10)
    assert storm.poll() == 0 and job not in recovery.active_jobs()
    with h5py.File(storm.directory / "session.h5") as f:
        assert f.attrs["closed_cleanly"]


def test_volume_wait_deadline_and_task_identity(storm, monkeypatch):
    cfg = storm.config
    xml = ElementTree.fromstring(recovery.task_xml(storm.job, "S-1-5-123"))
    assert xml.find(".//{*}LogonTrigger") is not None
    assert xml.find(".//{*}Interval").text == "PT1M"
    assert xml.find(".//{*}LogonType").text == "InteractiveToken"
    monkeypatch.setattr(recovery, "resolve_path", lambda record: None)
    cfg["deadline"] = time.time() + 1.0
    recovery.write(storm.job / "job.json", cfg)
    calls = []
    monkeypatch.setattr(recovery, "launch", lambda *a: calls.append(a))
    recovery.watch(storm.job)
    assert not calls and storm.stop_file.exists()
    assert "volume" in state(storm.job / "wait.json")["message"]
    assert not storm.directory.exists()


def test_interrupted_dark_requires_uncover(storm, monkeypatch):
    cfg = storm.config
    cfg["args"].append("--covered-dark")
    recovery.write(storm.job / "job.json", cfg)
    recovery.segment(storm.job)
    assert "Uncover" in state(storm.job / "wait.json")["message"]
    assert not storm.directory.exists()
    (storm.job / "sky-ready").touch()
    args = []
    monkeypatch.setattr(acquire, "main", lambda argv: args.extend(argv))
    recovery.segment(storm.job)
    assert "--covered-dark" not in args and "--reuse-dark" not in args


def test_resumed_dark_copied_with_checks(tmp_path):
    serial = "SIM-REF"
    with acquire.open_device("sim", serial, 10000) as dev:
        axis = dev.wavelength_nm
        ref = tmp_path / "original.npz"
        np.savez(
            ref,
            hardware_json=json.dumps(dev.metadata),
            wavelength_nm=axis,
            valid_mask=np.ones(len(axis), bool),
            median_counts=np.ones(len(axis)),
            utc_ns=[123],
        )
    args = [
        "--backend",
        "sim",
        "--serial",
        serial,
        "--integration-ms",
        "10",
        "--duration-s",
        "0.2",
        "--reuse-dark",
        str(ref),
        "--output",
    ]
    assert acquire.main(args + [str(tmp_path / "good")]) == 0
    assert (tmp_path / "good" / "covered_dark.npz").read_bytes() == ref.read_bytes()
    args[args.index(serial)] = "SIM-OTHER"
    assert acquire.main(args + [str(tmp_path / "bad")]) == 1
    assert "reference" in state(tmp_path / "bad" / "status.json")["message"]
