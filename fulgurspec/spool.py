"""Optional temporary, full-frame archive for recovering an independently triggered second view."""

import json
from pathlib import Path

import h5py
import numpy as np


STAMP = np.dtype(
    [
        ("seq", "<i8"),
        ("utc_ns", "<i8"),
        ("mono_ns", "<i8"),
        ("read_start_mono_ns", "<i8"),
        ("exposure_us", "<i8"),
    ]
)


class NightSpool:
    def __init__(
        self,
        directory,
        wavelengths_nm,
        metadata,
        *,
        valid_mask=None,
        filename="scratch.h5",
    ):
        axis = np.asarray(wavelengths_nm)
        if (
            axis.ndim != 1
            or not len(axis)
            or not np.isfinite(axis).all()
            or np.any(np.diff(axis) <= 0)
        ):
            raise ValueError(
                "Scratch archive needs a finite increasing wavelength axis"
            )
        self.pixels = len(axis)
        mask = (
            np.ones(self.pixels, bool)
            if valid_mask is None
            else np.asarray(valid_mask, bool)
        )
        if mask.shape != axis.shape or not mask.any():
            raise ValueError(
                "Scratch axis and quality mask must have one entry per pixel"
            )
        self.path = Path(directory) / filename
        self.file = h5py.File(self.path, "x")
        try:
            self.file.attrs.update(
                schema="lightningkeeper.scratch.v1",
                complete=False,
                committed=0,
                metadata_json=json.dumps(metadata, default=str),
            )
            self.file.create_dataset("wavelength_nm", data=axis)
            self.file.create_dataset("valid_mask", data=mask)
            self.index = self.file.create_dataset(
                "frames", (0,), maxshape=(None,), chunks=(128,), dtype=STAMP
            )
        except BaseException:
            self.file.close()
            raise
        self.rows = []
        self.spectra = []
        self.raw = None

    def push(self, frame):
        counts = np.asarray(frame.counts)
        if counts.shape != (self.pixels,) or counts.dtype.kind not in "uif":
            raise ValueError("Unexpected native spectrum shape or dtype")
        if self.raw is None:
            self.raw = self.file.create_dataset(
                "counts",
                (0, self.pixels),
                maxshape=(None, self.pixels),
                chunks=(16, self.pixels),
                dtype=counts.dtype,
                compression="gzip",
                compression_opts=1,
                shuffle=True,
                fletcher32=True,
            )
        if not np.can_cast(counts.dtype, self.raw.dtype, casting="safe"):
            raise ValueError("Detector dtype changed during scratch acquisition")
        start = frame.read_start_mono_ns
        self.rows.append(
            (
                frame.seq,
                frame.utc_ns,
                frame.mono_ns,
                -1 if start is None else start,
                frame.exposure_us,
            )
        )
        self.spectra.append(counts.copy())
        if len(self.rows) >= 16:
            self.flush()

    def flush(self):
        if not self.rows:
            return
        begin = int(self.file.attrs["committed"])
        end = begin + len(self.rows)
        self.index.resize((end,))
        self.raw.resize((end, self.pixels))
        self.raw[begin:end] = np.stack(self.spectra)
        self.index[begin:end] = np.array(self.rows, dtype=STAMP)
        self.file.flush()
        self.file.attrs.modify("committed", end)
        self.file.flush()
        self.spectra.clear()
        self.rows.clear()

    def close(self, complete=True):
        if self.file:
            try:
                self.flush()
                self.file.attrs.modify("complete", complete)
            finally:
                self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close(complete=exc_type is None)
