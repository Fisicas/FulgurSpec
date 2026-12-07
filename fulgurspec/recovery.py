"""Run-scoped Windows sign-in recovery. Each acquisition owns a new segment."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from .hardware import _lock_serial_file
from .locations import remember_path, resolve_path

ROOT = Path(__file__).resolve().parents[1]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def registry():
    return (
        Path(
            os.environ.get("FULGURSPEC_HOME")
            or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FulgurSpec"
        )
        / "storms"
    )


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    from .acquire import _write_json

    _write_json(path, data)


@contextmanager
def lease(job, name):
    with ExitStack() as stack:
        try:
            stack.enter_context(_lock_serial_file(job / (name + ".lock"), name))
        except RuntimeError:
            yield False
            return
        yield True


def launch(action, job, *extra):
    with (job / "recovery.log").open("ab") as log:
        return subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-m",
                "fulgurspec.recovery",
                action,
                str(job),
                *extra,
            ],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=FLAGS,
        )


def task_xml(job, sid):
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    args = subprocess.list2cmdline(
        ["-B", "-m", "fulgurspec.recovery", "watch", str(job)]
    )
    start = (
        (datetime.now(timezone.utc) + timedelta(minutes=1))
        .replace(microsecond=0)
        .isoformat()
    )
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
<Triggers><LogonTrigger><UserId>{sid}</UserId></LogonTrigger><TimeTrigger>
<Repetition><Interval>PT1M</Interval></Repetition><StartBoundary>{start}</StartBoundary></TimeTrigger></Triggers>
<Principals><Principal id="User"><UserId>{sid}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable><ExecutionTimeLimit>PT0S</ExecutionTimeLimit></Settings>
<Actions Context="User"><Exec><Command>{escape(str(windowless if windowless.exists() else exe))}</Command><Arguments>{escape(args)}</Arguments><WorkingDirectory>{escape(str(ROOT))}</WorkingDirectory></Exec></Actions></Task>"""


def scheduler(job, install):
    name = "FulgurSpec Storm " + job.name
    opts = {
        "capture_output": True,
        "text": True,
        "errors": "replace",
        "creationflags": FLAGS,
        "timeout": 25,
    }
    if install:
        who = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"], check=True, **opts
        )
        sid = next(
            (
                r[-1]
                for r in csv.reader(who.stdout.splitlines())
                if r and re.fullmatch(r"S-\d+(?:-\d+)+", r[-1])
            ),
            None,
        )
        if not sid:
            raise OSError("Cannot identify Windows user for storm recovery")
        xml = job / "watchdog.xml"
        xml.write_text(task_xml(job, sid), encoding="utf-16")
        command = ["schtasks", "/Create", "/TN", name, "/XML", str(xml)]
    else:
        command = ["schtasks", "/Delete", "/TN", name, "/F"]
    result = subprocess.run(command, check=False, **opts)
    if result.returncode:
        raise OSError((result.stderr or result.stdout).strip())


def active_jobs():
    return [
        p.parent
        for p in sorted(registry().glob("*/job.json"))
        if (p.parent / "armed").exists() and not (p.parent / "stop").exists()
    ]


def arm(base, name, channel, args, hours):
    if os.name != "nt":
        raise ValueError("Automatic sign-in recovery requires Windows")
    if not 0 < hours <= 168:
        raise ValueError("Enter a storm duration above zero and at most 168 hours")
    location = remember_path(base)
    if not (location.get("volume_guid") or location.get("volume_serial")):
        raise ValueError(
            "Recovery requires a local recording volume with a verified identity"
        )
    home = registry()
    home.mkdir(parents=True, exist_ok=True)
    job = home / name
    with lease(home, "arm") as acquired:
        if not acquired or any(
            read(p / "job.json")["channel"] == channel for p in active_jobs()
        ):
            raise ValueError("This station already has an armed storm")
        job.mkdir()
        args = list(args)
        for flag in ("--settings", "--metadata", "--pixel-mask"):
            if flag in args:
                i = args.index(flag) + 1
                source = Path(args[i])
                dest = job / (flag[2:] + source.suffix)
                shutil.copyfile(source, dest)
                args[i] = str(dest)
        environment = {
            key: os.environ[key]
            for key in (
                "FULGURSPEC_HOME",
                "LIGHTNINGKEEPER_HOME",
                "LIGHTKEEPER_HOME",
                "FULGURSPEC_USB_DEPS",
                "LIGHTNINGKEEPER_USB_DEPS",
                "OCEANDIRECT_HOME",
            )
            if key in os.environ
        }
        write(
            job / "job.json",
            {
                "channel": channel,
                "args": args,
                "volume": location,
                "environment": environment,
                "deadline": time.time() + hours * 3600,
                "name": name,
            },
        )
        try:
            scheduler(job, True)
            (job / "armed").touch()
            launch("watch", job, "--initial")
        except (OSError, subprocess.SubprocessError) as exc:
            (job / "stop").touch()
            raise OSError(f"Storm recovery could not start: {exc}") from exc
    return job


def ending(job, cfg):
    if time.time() >= cfg["deadline"]:
        (job / "stop").touch(exist_ok=True)
    return (job / "stop").exists()


def segment(job, initial=False):
    from . import acquire

    with lease(job, "segment") as owned:
        if not owned:
            return
        cfg = read(job / "job.json")
        os.environ.update(cfg.get("environment", {}))
        if ending(job, cfg):
            return
        base = resolve_path(cfg["volume"])
        if base is None or not base.is_dir():
            return
        current = job / "current.json"
        prior = read(current) if current.exists() else {}
        index = prior.get("index", 0) + 1
        name = cfg["name"] if index == 1 else f"{cfg['name']}_seg{index:04d}"
        directory = base / name
        args = list(cfg["args"])
        args.extend(["--end-unix", str(cfg["deadline"])])
        args[args.index("--output") + 1] = str(directory)
        args[args.index("--stop-file") + 1] = str(job / "stop")
        original = base / cfg["name"]
        if "--covered-dark" in args and not (initial and index == 1):
            args.remove("--covered-dark")
            if (
                not (original / "uncovered.confirmed").exists()
                and not (job / "sky-ready").exists()
            ):
                write(
                    job / "wait.json",
                    {
                        "message": "Uncover input and confirm in the console before recovery"
                    },
                )
                return
            if (original / "covered_dark.npz").is_file():
                args.extend(["--reuse-dark", str(original / "covered_dark.npz")])
            elif (original / "uncovered.confirmed").exists():
                write(
                    job / "wait.json",
                    {"message": "Waiting for the original covered reference"},
                )
                return
        metadata = read(Path(args[args.index("--metadata") + 1]))
        last_ns = prior.get("previous_last_reported_utc_ns")
        if prior:
            try:
                last_ns = (
                    read(base / prior["name"] / "status.json").get("utc_ns") or last_ns
                )
            except (ValueError, OSError):
                pass
        metadata.update(
            storm_id=cfg["name"],
            segment=index,
            previous_segment=prior.get("name"),
            previous_last_reported_utc_ns=last_ns,
        )
        meta = job / f"segment_{index:04d}.json"
        write(meta, metadata)
        args[args.index("--metadata") + 1] = str(meta)
        write(
            current,
            {
                "index": index,
                "name": name,
                "directory": str(directory),
                "launched": time.time(),
                "pid": os.getpid(),
                "previous_last_reported_utc_ns": last_ns,
            },
        )
        (job / "wait.json").unlink(missing_ok=True)
        if ending(job, cfg):
            return
        return acquire.main(args)


def watch(job, initial=False):
    with lease(job, "supervisor") as owned:
        if not owned or not (job / "armed").exists():
            return
        write(
            job / "supervisor.json",
            {"pid": os.getpid(), "storm": job.name, "started": time.time()},
        )
        cfg = read(job / "job.json")
        delay = 2
        while not ending(job, cfg):
            with lease(job, "segment") as free:
                pass
            if not free:  # A worker survived its original supervisor.
                time.sleep(1)
                continue
            base = resolve_path(cfg["volume"])
            if base is None or not base.is_dir():
                write(
                    job / "wait.json",
                    {"message": "Waiting for the original recording volume"},
                )
                initial = False
            else:
                began = time.monotonic()
                worker = launch("segment", job, *(["--initial"] if initial else []))
                initial = False
                while worker.poll() is None:
                    ending(job, cfg)
                    time.sleep(0.5)
                if time.monotonic() - began > 60:
                    delay = 2
                if not ending(job, cfg) and not (job / "wait.json").exists():
                    write(
                        job / "wait.json",
                        {"message": "Recorder interrupted; retrying the same station"},
                    )
            until = time.monotonic() + delay
            while time.monotonic() < until and not ending(job, cfg):
                if (
                    (job / "sky-ready").exists()
                    and (job / "wait.json").exists()
                    and "Uncover" in read(job / "wait.json")["message"]
                ):
                    break
                time.sleep(0.5)
            delay = min(60, delay * 2)
        # A surviving orphan may still be flushing a final event.
        while True:
            with lease(job, "segment") as free:
                if free:
                    break
            time.sleep(0.5)
        (job / "finished").touch()
        scheduler(job, False)
        (job / "armed").unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["segment", "watch"])
    parser.add_argument("job", type=Path)
    parser.add_argument("--initial", action="store_true")
    ns = parser.parse_args()
    raise SystemExit((segment if ns.action == "segment" else watch)(ns.job, ns.initial))
