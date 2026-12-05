import csv
import json
from pathlib import Path
import tempfile
import unittest

import h5py
import numpy as np

from lightningkeeper.acquire import main as acquire
from lightningkeeper.glm import match
from lightningkeeper.pair import extract, read_pulses

ROOT = Path(__file__).resolve().parents[1]


class PairedRecordingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)

    def replay(self, name, suppress=False):
        run = self.base / name
        command = [
            "--backend",
            "replay",
            "--replay-file",
            str(ROOT / "examples" / f"{name}_event50.npz"),
            "--spool",
            "--output",
            str(run),
        ]
        if suppress:
            settings = self.base / "controls.json"
            settings.write_text(
                json.dumps(dict(oxygen_sigma=1e5, pair_sigma=1e5, broadband_sigma=1e5))
            )
            command += ["--settings", str(settings)]
        self.assertEqual(acquire(command), 0)
        return run

    def test_untriggered_partner_is_recovered_from_scratch(self):
        maya = self.replay("maya")
        usb = self.replay("usb650", suppress=True)
        self.assertEqual(len(read_pulses(usb, "usb")), 0)
        dest = self.base / "paired.h5"
        self.assertEqual(extract(maya, usb, dest), 1)
        with h5py.File(dest, "r") as f:
            self.assertTrue(f.attrs["complete"])
            peer = f["window_000001/B"]
            self.assertGreater(len(peer["background_frame_index"]), 12)
            np.testing.assert_array_equal(
                peer["background_counts"][:],
                np.median(peer["background_raw_counts"][:], axis=0),
            )
            np.testing.assert_array_equal(
                peer["excess_counts"][:],
                peer["raw_counts"][:] - peer["background_counts"][:],
            )
            with np.load(ROOT / "examples/usb650_event50.npz") as ref:
                np.testing.assert_array_equal(
                    peer["raw_counts"][:], ref["counts"][peer["frames"]["seq"]]
                )
        with self.assertRaises(FileExistsError):
            extract(maya, usb, dest)

    def test_glm_group_filter_and_incomplete_coverage(self):
        run = self.replay("maya")
        (pulse,) = read_pulses(run, "maya")
        path = self.base / "fixture.nc"
        with h5py.File(path, "x") as f:
            f.attrs.update(
                time_coverage_start="2026-12-04T17:22:40Z",
                time_coverage_end="2026-12-04T17:23:00Z",
            )
            for name, data in {
                "group_lat": [33.0, 33.0, 36.0],
                "group_lon": [-84.0] * 3,
                "group_quality_flag": [0, 1, 0],
                "group_id": [4, 5, 6],
                "group_parent_flash_id": [17, 18, 22],
            }.items():
                f.create_dataset(name, data=data)
            offsets = f.create_dataset(
                "group_time_offset", data=np.array([12170] * 3, dtype=np.int16)
            )
            # Real NOAA LCFA files expose singleton CF attributes through HDF5.
            offsets.attrs.update(
                scale_factor=np.array([0.001], dtype=np.float32),
                add_offset=np.array([0.0], dtype=np.float32),
                units="seconds since 2026-12-04 17:22:40",
            )
        out = self.base / "groups.csv"
        self.assertEqual(match(run, [path], out, 33.0, -84.0), 1)
        with out.open() as handle:
            (row,) = csv.DictReader(handle)
        self.assertEqual(
            (row["id"], row["parent_flash_id"], row["status"]), ("4", "17", "candidate")
        )
        self.assertEqual(int(row["ground_start_utc_ns"]), pulse.start)
        other = self.base / "missing.csv"
        self.assertEqual(match(run, [path], other, 33.0, -84.0, offset_ms=30000), 0)
        with other.open() as handle:
            self.assertEqual(
                next(csv.DictReader(handle))["status"],
                "incomplete supplied time coverage",
            )


if __name__ == "__main__":
    unittest.main()
