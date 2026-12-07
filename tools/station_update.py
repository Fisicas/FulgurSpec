"""Windows station bootstrap. Publish a candidate only after a hardware-free checkout."""

import contextlib
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STATE = (
    Path(os.environ["LOCALAPPDATA"])
    / "FulgurSpec"
    / "updates"
    / hashlib.sha256(os.fsencode(str(ROOT).casefold())).hexdigest()[:16]
)

# Run in the candidate interpreter, exactly as subsequent workers will run.
SMOKE = """
import sys
from pathlib import Path
import tkinter as tk
import numpy, h5py, matplotlib, PIL.ImageTk, libusb_package, usb
from seabreeze.pyseabreeze.api import _seabreeze_device_factory
from fulgurspec import __version__, gui, acquire, recovery, rolling
from packaging.requirements import Requirement
from importlib.metadata import version
root = Path.cwd()
if Path(gui.__file__).resolve().parents[1] != root.resolve():
    raise RuntimeError("Wrong FulgurSpec module path")
for file in ("requirements.txt", "requirements-usb650.txt"):
    for line in (root/file).read_text().splitlines():
        line = line.partition("#")[0].strip()
        if not line or line.startswith("-r "):
            continue
        req = Requirement(line)
        if (req.marker is None or req.marker.evaluate()) and version(req.name) not in req.specifier:
            raise RuntimeError(f"Station dependency mismatch: {req}")
if libusb_package.get_libusb1_backend() is None:
    raise RuntimeError("USB native library failed to load")
window = tk.Tk()
window.withdraw()
pane = gui.StormExample(window)
pane.draw(gui.appearance.DARK)
window.update_idletasks()
window.destroy()
print("Verified FulgurSpec", __version__)
"""


def git(*args, timeout=60):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args],
        text=True,
        timeout=timeout,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
    ).strip()


@contextlib.contextmanager
def update_lock():
    with (STATE / "update.lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"1")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def paths(folder):
    python = folder / "runtime" / "python.exe"
    if not python.is_file():
        python = folder / "venv" / "Scripts" / "python.exe"
    return python, folder / "FulgurSpec"


def verify(python, app):
    subprocess.run(
        [python, "-B", "-X", "utf8", "-c", SMOKE], cwd=app, check=True, timeout=90
    )


def build(commit):
    folder = Path(tempfile.mkdtemp(prefix=commit + "-", dir=STATE))
    python, app = paths(folder)
    try:
        archive = folder / "source.zip"
        git("archive", "--format=zip", "-o", str(archive), commit)
        with zipfile.ZipFile(archive) as z:
            z.extractall(app)
        archive.unlink()
        portable = ROOT.parent / "runtime"
        if (portable / "python312._pth").is_file() and (
            ROOT.parent / "usb_deps"
        ).is_dir():
            shutil.copytree(portable, folder / "runtime")
            shutil.copytree(ROOT.parent / "usb_deps", folder / "usb_deps")
            python, app = paths(folder)
            try:
                verify(python, app)
                return folder
            except subprocess.CalledProcessError:
                print(
                    "Bundled dependencies failed validation. Trying a fresh Python 3.12 environment.",
                    flush=True,
                )
            shutil.rmtree(folder / "runtime")
            shutil.rmtree(folder / "usb_deps")
        base = [sys.executable]
        if Path(sys.executable).with_name("python312._pth").is_file():
            base = ["py", "-3.12"]
        subprocess.run([*base, "-m", "venv", str(folder / "venv")], check=True)
        python, app = paths(folder)
        subprocess.run(
            [
                python,
                "-m",
                "pip",
                "--disable-pip-version-check",
                "install",
                "--no-input",
                "-r",
                "requirements-usb650.txt",
            ],
            cwd=app,
            check=True,
            timeout=600,
        )
        verify(python, app)
        return folder
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def active():
    pointer = STATE / "active.json"
    if not pointer.exists():
        return None
    value = json.loads(pointer.read_text(encoding="utf8"))
    if not re.fullmatch(r"[0-9a-f]{40,64}-[a-z0-9_]+", value):
        raise ValueError("Invalid managed station pointer")
    folder = STATE / value
    python, app = paths(folder)
    if not python.is_file() or not (app / "fulgurspec" / "__main__.py").is_file():
        raise ValueError("Managed installation is incomplete")
    return folder


def select():
    STATE.mkdir(parents=True, exist_ok=True)
    try:
        with update_lock():
            old = active()
            ref = "refs/fulgurspec/station-main"
            git("fetch", "--no-tags", "origin", "refs/heads/main:" + ref)
            commit = git("rev-parse", "--verify", ref + "^{commit}")
            if old and old.name.partition("-")[0] == commit:
                return old
            if old:
                git("merge-base", "--is-ancestor", old.name.partition("-")[0], commit)
            print("Preparing FulgurSpec", commit[:12], flush=True)
            folder = build(commit)
            temp = STATE / ("active-" + uuid.uuid4().hex + ".tmp")
            temp.write_text(json.dumps(folder.name), encoding="utf8")
            os.replace(temp, STATE / "active.json")
            return folder
    except (OSError, subprocess.SubprocessError, ValueError, zipfile.BadZipFile) as exc:
        old = active()
        if old is None:
            raise RuntimeError(
                f"First station installation could not finish: {exc}"
            ) from exc
        print(
            f"Update unavailable ({exc}). Opening previously verified {old.name[:12]}.",
            file=sys.stderr,
        )
        return old


def main():
    folder = select()
    python, app = paths(folder)
    print(f"Station build {folder.name[:12]}", flush=True)
    return subprocess.call(
        [python, "-B", "-X", "utf8", "-m", "fulgurspec", *sys.argv[1:]], cwd=app
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(str(exc))
