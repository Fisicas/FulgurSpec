"""Measure free space and recent on-disk growth without opening acquisition HDF5 files."""

import os
import shutil
from collections import deque
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DiskSample:
    volume: int
    free_bytes: int
    runs: tuple[Path, ...]
    bytes_written: int
    has_scratch: bool


def sample_disk(destination, active_dirs):
    """Measure all local active runs sharing the selected output volume."""
    candidate = Path(destination).expanduser().absolute()
    folder = next(p for p in (candidate, *candidate.parents) if p.is_dir())
    volume = folder.stat().st_dev
    free = shutil.disk_usage(folder).free
    same_volume = []
    total = 0
    scratch = False
    for run in active_dirs:
        if not run.is_dir() or run.stat().st_dev != volume:
            continue
        same_volume.append(run)
        for parent in (run, run / "events"):
            if not parent.is_dir():
                continue
            with os.scandir(parent) as entries:
                for entry in entries:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            scratch |= entry.name == "scratch.h5" and parent == run
                    except FileNotFoundError:
                        # A writer can rename a completed event during this sample.
                        continue
    return DiskSample(volume, free, tuple(sorted(same_volume)), total, scratch)


class DiskTrend:
    """Use up to two minutes of growth across the same set of actively writing runs."""

    def __init__(self):
        self.key = None
        self.points = deque()

    def describe(self, sample, now):
        key = (sample.volume, sample.runs)
        if key != self.key or (
            self.points and sample.bytes_written < self.points[-1][1]
        ):
            self.points.clear()
            self.key = key
        self.points.append((now, sample.bytes_written))
        while len(self.points) > 1 and self.points[1][0] <= now - 120:
            self.points.popleft()
        free = f"{sample.free_bytes / 1e9:,.1f} GB free"
        if not sample.runs or not sample.has_scratch:
            return free
        start, initial_size = self.points[0]
        elapsed = now - start
        growth = sample.bytes_written - initial_size
        if elapsed < 60 or growth < 1_000_000:
            return free + "   •   measuring recorder write rate"
        rate = growth / elapsed
        hours = sample.free_bytes / rate / 3600
        return (
            f"{free}   •   {rate * 3600 / 1e9:.2f} GB/h from {len(sample.runs)} local "
            f"recorder(s) on this volume   •   ~{hours:.1f} h at this rate"
        )
