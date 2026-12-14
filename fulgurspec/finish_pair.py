"""Wait for two explicitly selected station segments, then archive the pair."""

import argparse
import json
import time
from pathlib import Path

import h5py

from .archive import create_archive
from .recovery import registry


def state(run):
    status = json.loads((run / "status.json").read_text(encoding="utf-8"))
    if status["state"] == "error":
        raise ValueError(f"{run.name}: {status.get('message', 'recording error')}")
    return status["state"]


def scratch(run):
    path = run / "scratch.h5"
    if path.is_symlink() or not path.is_file() or path.resolve().parent != run:
        raise ValueError(f"Expected a regular scratch file in {run}")
    return path


def identity(path):
    st = path.stat()
    return st.st_dev, st.st_ino


def final_segment(run, metadata):
    storm = metadata.get("storm_id")
    if not storm:
        return True
    if storm != run.name or metadata.get("segment") != 1:
        return False
    job = registry() / storm
    try:
        current = json.loads((job / "current.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (
        (job / "stop").is_file()
        and current.get("index") == 1
        and current.get("name") == run.name
    )


def finish(run_a, run_b, output, *, release=False, interval=3):
    runs = [Path(p).resolve(strict=True) for p in (run_a, run_b)]
    output = Path(output).resolve()
    if (
        output.exists()
        or runs[0] == runs[1]
        or any(output.is_relative_to(r) for r in runs)
    ):
        raise ValueError(
            "Select two distinct runs and a new ZIP outside both run folders"
        )
    paths = [scratch(r) for r in runs]
    identities = [identity(p) for p in paths]
    if release and any(state(r) != "recording" for r in runs):
        raise ValueError(
            "Scratch release can only be armed while both segments are recording"
        )
    if release and any(not ino for _, ino in identities):
        raise ValueError(
            "The recording filesystem cannot identify the scratch files for release"
        )
    print("Waiting for both segments to close.", flush=True)
    while True:
        states = [state(r) for r in runs]
        if states == ["stopped", "stopped"]:
            break
        time.sleep(interval)
    if identities != [identity(scratch(r)) for r in runs]:
        raise ValueError("A selected scratch file changed identity; originals retained")
    signatures = [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    with (
        h5py.File(runs[0] / "session.h5", "r") as a,
        h5py.File(runs[1] / "session.h5", "r") as b,
    ):
        metas = [json.loads(f.attrs["metadata_json"]) for f in (a, b)]
        if any(
            json.loads(f.attrs.get("settings_json", "{}")).get("profile") == "meteor"
            for f in (a, b)
        ):
            release = False
        frames = [f["frames"] for f in (a, b)]
        if any(not len(t) for t in frames) or max(
            int(t[0]["utc_ns"]) for t in frames
        ) > min(int(t[-1]["utc_ns"]) for t in frames):
            raise ValueError("Station segments have no common observing interval")
        if metas[0]["serial"] == metas[1]["serial"]:
            raise ValueError("Select different spectrometers")
    print("Cross-referencing and verifying both station archives.", flush=True)
    result = create_archive(*runs, output)
    warning_count = result["station_windows_with_warnings"]
    if not release or warning_count:
        return f"Verified {result['windows']} windows; {warning_count} coverage/timing warnings. Both scratch files retained."
    if not all(final_segment(r, m) for r, m in zip(runs, metas)):
        return "Verified archive. Recovery history needs cross-segment pairing; scratch retained."
    # The archive is published and read back by create_archive before deletion is possible.
    for i, r in enumerate(runs):
        p = scratch(r)
        if (
            state(r) != "stopped"
            or identity(p) != identities[i]
            or (p.stat().st_size, p.stat().st_mtime_ns) != signatures[i]
        ):
            raise ValueError("Source changed during archival; scratch retained")
    for p in paths:
        p.unlink()
        print(f"Released {p}", flush=True)
    return f"Verified {result['windows']} windows and released both scratch files."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("run_a", "run_b", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--release-scratch", action="store_true")
    args = parser.parse_args()
    print(
        finish(args.run_a, args.run_b, args.output, release=args.release_scratch),
        flush=True,
    )
