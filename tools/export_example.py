"""Export a continuous native-pixel LightKeeper burst excerpt from a closed hourly shard."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

import h5py
import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shard", type=Path)
    p.add_argument("metadata", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--center", default="2026-12-04T17:22:52.189+00:00")
    p.add_argument("--instrument", choices=["maya", "usb650"], required=True)
    p.add_argument("--calibration", type=Path)
    args = p.parse_args()
    center = datetime.fromisoformat(args.center)
    if center.tzinfo is None:
        p.error("Supply an ISO time including a UTC offset")
    zero = round(center.timestamp() * 1e9)
    meta = json.loads(args.metadata.read_text(encoding="utf-8"))
    with args.shard.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with h5py.File(args.shard, "r") as src:
        burst = src["burst"]
        times = burst["t_wall_ns"][:]
        rows = np.flatnonzero(
            (times >= zero - 5_500_000_000) & (times <= zero + 3_500_000_000)
        )
        if len(rows) < 60 or len(np.unique(burst["burst_id"][rows])) != 1:
            raise ValueError("Expected one well-sampled contiguous burst")
        irange = slice(rows[0], rows[-1] + 1)
        device = src["wavelength_nm_device"][:]
        axis = device.copy()
        if args.calibration:
            coef = json.loads(args.calibration.read_text())["result"][
                "coefficients_low_to_high"
            ]
            axis = np.polynomial.polynomial.polyval(np.arange(len(device)), coef)
        valid = np.ones(len(device), dtype=bool)
        valid[meta["hot_pixels"]["hot"] + meta["hot_pixels"]["cold"]] = False
        assert np.all(np.diff(times[irange]) > 0) and np.all(
            burst["int_us"][irange] == 50000
        )
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("xb") as dest:
            np.savez_compressed(
                dest,
                wavelength_nm=axis,
                wavelength_nm_device=device,
                counts=burst["spectrum"][irange],
                utc_ns=times[irange],
                exposure_us=50000,
                valid_mask=valid,
                serial=f"example-{args.instrument}",
                saturation_counts=meta["saturation_level_counts"],
                source_sha256=digest,
                source_rows_inclusive=[int(rows[0]), int(rows[-1])],
            )
        print(
            args.instrument,
            len(rows),
            "frames",
            len(axis),
            "pixels",
            "source SHA-256",
            digest,
        )


if __name__ == "__main__":
    main()
