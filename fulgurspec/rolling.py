"""Same-host rolling scratch, with a durable full timing/trigger index per station."""

import os
import socket
import threading
import uuid
from contextlib import ExitStack
from pathlib import Path

import h5py
import numpy as np

from .hardware import _lock_serial_file
from .spool import NightSpool

STATIONS = ("maya", "usb650")
BLOCK_NS = 60_000_000_000


def _raw(root, station, epoch):
    return root / station / f"{epoch}.h5"


def _product(root, epoch):
    return root / f"pair-{epoch}.h5"


def _index(stack, root, station, epoch):
    raw = _raw(root, station, epoch)
    if raw.is_file():
        return stack.enter_context(h5py.File(raw, "r"))
    pair = stack.enter_context(h5py.File(_product(root, epoch), "r"))
    return pair[station]


def _intervals(mask):
    edges = np.flatnonzero(np.diff(mask.astype(int), prepend=0, append=0))
    return [slice(a, b) for a, b in edges.reshape(-1, 2)]


def _selection(stack, root, epoch, width):
    triggers = []
    centers = {}
    context = 0
    coverage = {}
    clock_offsets = {}
    identities = set()
    for station in STATIONS:
        times, sequences, exposures = [], [], []
        for k in (epoch - 1, epoch, epoch + 1):
            source = _index(stack, root, station, k)
            if (
                not source.attrs["complete"]
                or source.attrs["epoch"] != k
                or source.attrs["block_station"] != station
                or source.attrs["session"] != root.name
            ):
                return
            rows = source["frames"][:]
            flags = source["triggered"][:]
            identities.add((source.attrs["host"], bool(source.attrs["simulated"])))
            t = rows["mono_ns"]
            if len(t) == 0 or len(flags) != len(t) or not np.all(t // width == k):
                return
            if (
                flags.dtype != np.dtype(bool)
                or flags.shape != t.shape
                or len(t) != source.attrs["committed"]
                or np.any(rows["exposure_us"] <= 0)
            ):
                return
            triggers.extend(t[flags])
            times.extend(t)
            sequences.extend(rows["seq"])
            exposures.extend(rows["exposure_us"] * 1000)
            context = max(context, int(source.attrs["context_ns"]))
            if k == epoch:
                if source["counts"].shape != (len(rows), len(source["wavelength_nm"])):
                    return
                centers[station] = source
                clock_offsets[station] = int(np.median(rows["utc_ns"] - t))
        coverage[station] = np.array(times), np.array(sequences), np.array(exposures)
    if (
        len(identities) != 1
        or abs(clock_offsets["maya"] - clock_offsets["usb650"]) > 2_000_000_000
    ):
        return
    # Allow a nominal exposure on either side of a host read-return timestamp.
    margin = context + max(exp.max() for _, _, exp in coverage.values())
    if margin >= width:
        return
    lo, hi = epoch * width - margin, (epoch + 1) * width + margin
    for times, seq, exp in coverage.values():
        if np.any(np.diff(times) <= 0) or times[0] > lo or times[-1] < hi:
            return
        inside = (times[1:] >= lo) & (times[:-1] <= hi)
        if np.any(np.diff(seq)[inside] != 1) or np.any(
            np.diff(times)[inside] > 1.5 * exp[1:][inside] + 5_000_000
        ):
            return
    hits = np.sort(np.array(triggers, dtype=np.int64))
    masks = {}
    for station, center in centers.items():
        times = center["frames"]["mono_ns"]
        masks[station] = np.searchsorted(hits, times - margin) < np.searchsorted(
            hits, times + margin, side="right"
        )
    return centers, masks, margin


def compact_one(root, epoch, width=BLOCK_NS):
    """Called with the pair lock. Retain edge, incomplete and ambiguous blocks."""
    target = _product(root, epoch)
    raw = [_raw(root, station, epoch) for station in STATIONS]
    if target.exists() or not all(p.is_file() for p in raw):
        return False
    for k in (epoch - 1, epoch + 1):
        if not _product(root, k).exists() and not all(
            _raw(root, s, k).exists() for s in STATIONS
        ):
            return False
    temp = target.with_suffix(f".{uuid.uuid4().hex}.partial")
    try:
        with ExitStack() as stack:
            selected = _selection(stack, root, epoch, width)
            if selected is None:
                return False
            centers, masks, margin = selected
            with h5py.File(temp, "x") as dest:
                dest.attrs.update(
                    schema="fulgurspec.paired-block.v1",
                    margin_ns=margin,
                    block_ns=width,
                    session=root.name,
                )
                for station, src in centers.items():
                    dst = dest.create_group(station)
                    dst.attrs.update(dict(src.attrs))
                    for key in ("frames", "triggered", "wavelength_nm", "valid_mask"):
                        src.copy(key, dst)
                    rows = np.flatnonzero(masks[station])
                    dst.create_dataset("retained_rows", data=rows)
                    spectra = src["counts"]
                    data = dst.create_dataset(
                        "counts",
                        (len(rows), spectra.shape[1]),
                        dtype=spectra.dtype,
                        compression="gzip",
                        compression_opts=1,
                        shuffle=True,
                        fletcher32=True,
                    )
                    offset = 0
                    for span in _intervals(masks[station]):
                        n = span.stop - span.start
                        data[offset : offset + n] = spectra[span]
                        offset += n
            with h5py.File(temp, "r") as check:
                for station, src in centers.items():
                    dst = check[station]
                    for key in ("frames", "triggered", "wavelength_nm", "valid_mask"):
                        if src[key][:].tobytes() != dst[key][:].tobytes():
                            raise OSError(
                                f"Index verification failed for {station}/{key}"
                            )
                    rows = np.flatnonzero(masks[station])
                    if (
                        not np.array_equal(rows, dst["retained_rows"][:])
                        or dst["counts"].shape != (len(rows), src["counts"].shape[1])
                        or dst["counts"].dtype != src["counts"].dtype
                        or dict(src.attrs) != dict(dst.attrs)
                    ):
                        raise OSError(f"Archive verification failed for {station}")
                    offset = 0
                    for span in _intervals(masks[station]):
                        n = span.stop - span.start
                        if (
                            dst["counts"][offset : offset + n].tobytes()
                            != src["counts"][span].tobytes()
                        ):
                            raise OSError(f"Spectrum verification failed for {station}")
                        offset += n
            with temp.open("r+b") as handle:
                os.fsync(handle.fileno())
            temp.rename(target)
        for path in raw:
            path.unlink()
        return True
    finally:
        temp.unlink(missing_ok=True)


def compact_ready(root, width=BLOCK_NS):
    issues = []
    with ExitStack() as lock:
        try:
            lock.enter_context(
                _lock_serial_file(root / "compact.lock", "paired compactor")
            )
        except RuntimeError:
            return
        for path in sorted((root / "maya").glob("*.h5")):
            if path.stem.isdecimal():
                try:
                    compact_one(root, int(path.stem), width)
                except (OSError, ValueError, KeyError, RuntimeError) as exc:
                    issues.append(f"{path.stem}: {exc}")
    if issues:
        raise OSError(" | ".join(issues))


class RollingSpool:
    def __init__(self, root, station, run, axis, metadata, mask, settings):
        self.root, self.station = Path(root), station
        self.folder = self.root / station
        self.folder.mkdir(parents=True, exist_ok=False)
        self.axis, self.mask = axis, mask
        self.meta = dict(metadata, source_run=str(run))
        self.context = int(
            max(4, settings.background_s + settings.pre_s, settings.post_s) * 1e9
        )
        self.epoch = self.spool = None
        self.flags = []
        self.status = "Waiting for completed paired blocks"
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._compact, daemon=True)
        self.thread.start()

    def _check(self):
        try:
            compact_ready(self.root)
            verified = sum(1 for _ in self.root.glob("pair-*.h5"))
            self.status = f"{verified} verified paired blocks"
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            self.status = f"Compaction needs attention: {exc}"
            try:
                (self.folder / "compaction-error.txt").write_text(
                    self.status, encoding="utf8"
                )
            except OSError:
                pass  # A full volume may only permit reporting through recorder status.

    def _compact(self):
        while True:
            self._check()
            if self.stop.wait(5):
                break

    def seal(self, complete):
        if self.spool is None:
            return
        spool = self.spool
        try:
            spool.file.create_dataset("triggered", data=np.array(self.flags, bool))
            spool.file.attrs.update(
                epoch=self.epoch,
                context_ns=self.context,
                block_station=self.station,
                session=self.root.name,
                host=socket.gethostname(),
                simulated=bool(self.meta.get("simulated")),
            )
        finally:
            spool.close(complete)
        if complete:
            spool.path.rename(_raw(self.root, self.station, self.epoch))
        self.spool = None

    def push_result(self, frame, result):
        k = int(frame.mono_ns) // BLOCK_NS
        if k != self.epoch:
            self.seal(True)
            self.epoch = k
            self.flags = []
            self.spool = NightSpool(
                self.folder,
                self.axis,
                self.meta,
                valid_mask=self.mask,
                filename=f"{k}.partial",
            )
        self.spool.push(frame)
        self.flags.append(bool(result.triggered))

    def __enter__(self):
        return self

    def __exit__(self, typ, value, tb):
        try:
            self.seal(typ is None)
        finally:
            self.stop.set()
            self.thread.join()
        if typ is None:
            self._check()
