"""Replay the contiguous Dec 4 burst windows and covered detector controls."""

import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import tempfile

import h5py
import numpy as np

from lightningkeeper.detector import Frame
from lightningkeeper.storage import Recorder


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def replay(output, fixture, counts, times, exposures):
    previous_mono = -1
    hits, ready = [], 0
    with Recorder(
        output,
        fixture["wavelength_nm"],
        {"saturation_counts": float(fixture["saturation_counts"])},
        valid_mask=fixture["valid_mask"],
    ) as recorder:
        for index, (t, values, exposure) in enumerate(
            zip(times, counts, exposures, strict=True)
        ):
            # These LightKeeper records contain UTC returns only. Preserve measured
            # inter-frame cadence and stable row order for tied returns.
            elapsed = max(previous_mono + 1, int(t) - int(times[0]))
            previous_mono = elapsed
            result = recorder.push(Frame(index, int(t), elapsed, int(exposure), values))
            if result.triggered:
                hits.append(int(t))
            ready += int(result.state == "armed")
    return hits, ready, len(list((output / "events").glob("*.h5")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--analysis",
        type=Path,
        required=True,
        help="December 4 directory containing dual_storm_v01",
    )
    parser.add_argument("--maya-run", type=Path, required=True)
    parser.add_argument("--usb-run", type=Path, required=True)
    args = parser.parse_args()
    dual = args.analysis / "dual_storm_v01"
    pairs = read_csv(dual / "usb/usb_at_maya_raw_frames.csv")
    selected = read_csv(dual / "maya/qualifying_exposures.csv")
    maya_rows = {
        r["timestamp_EST"]: int(r["source_row_zero_based"])
        for r in selected
        if r["table"] == "burst"
    }
    targets = {
        int(p["maya_event"]): round(
            datetime.fromisoformat(p["maya_EST"]).timestamp() * 1e9
        )
        for p in pairs
    }
    examples = Path(__file__).resolve().parents[1] / "examples"
    for model, run in [("maya", args.maya_run), ("usb650", args.usb_run)]:
        with (
            tempfile.TemporaryDirectory() as temp,
            np.load(examples / f"{model}_event50.npz") as fixture,
        ):
            output = Path(temp)
            burst_ids = set()
            hits = []
            frames = archives = 0
            for record in pairs:
                index = (
                    maya_rows[record["maya_EST"]]
                    if model == "maya"
                    else int(record["usb_row"])
                )
                file = record["source"]
                with h5py.File(run / file, "r") as h:
                    if not np.array_equal(
                        h["wavelength_nm_device"][:], fixture["wavelength_nm_device"]
                    ):
                        raise ValueError(
                            f"Unexpected {model} wavelength axis in {file}"
                        )
                    group = h["burst"]
                    bid = int(group["burst_id"][index])
                    if (file, bid) in burst_ids:
                        continue
                    burst_ids.add((file, bid))
                    rows = np.flatnonzero(group["burst_id"][:] == bid)
                    burst_hits, _, groups = replay(
                        output / f"burst_{len(burst_ids)}",
                        fixture,
                        group["spectrum"][rows],
                        group["t_wall_ns"][rows],
                        group["int_us"][rows],
                    )
                    hits.extend(burst_hits)
                    frames += len(rows)
                    archives += groups
            found = [
                key
                for key, t in targets.items()
                if any(abs(hit - t) <= 800_000_000 for hit in hits)
            ]
            outside = sum(
                all(abs(hit - t) > 800_000_000 for t in targets.values())
                for hit in hits
            )
            print(
                json.dumps(
                    dict(
                        model=model,
                        burst_ids=sorted(burst_ids),
                        frames=frames,
                        trigger_frames=len(hits),
                        event_files=archives,
                        recovered=found,
                        outside_frames=outside,
                    )
                )
            )
            with h5py.File(next(run.glob("*0000_*h5")), "r") as h:
                dark = h["dark_scans"]
                for us in (10_000, 20_000, 50_000):
                    rows = np.flatnonzero(dark["int_us"][:] == us)
                    hits, ready, archives = replay(
                        output / f"dark_{us}",
                        fixture,
                        dark["spectrum"][rows],
                        dark["t_wall_ns"][rows],
                        dark["int_us"][rows],
                    )
                    print(
                        json.dumps(
                            dict(
                                model=model,
                                control="covered",
                                exposure_us=us,
                                frames=len(rows),
                                armed_untriggered=ready,
                                trigger_frames=len(hits),
                                event_files=archives,
                            )
                        )
                    )


if __name__ == "__main__":
    main()
