import tempfile
import unittest
from pathlib import Path

import h5py
import numpy as np

from lightningkeeper.detector import Frame, Settings
from lightningkeeper.storage import Recorder


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "run"
        self.w = np.linspace(390, 925, 1071)
        self.oxygen = np.exp(-4 * np.log(2) * ((self.w - 777.417) / 1.8) ** 2)
        self.nitrogen = np.exp(-4 * np.log(2) * ((self.w - 821.75) / 1.8) ** 2)
        self.valid = np.ones(len(self.w), bool)
        self.valid[300] = False
        self.epoch = 1_800_000_000_000_000_000

    def recorder(self):
        return Recorder(
            self.path,
            self.w,
            {"saturation_counts": 4000.0},
            Settings(background_s=2.0, post_s=0.5),
            valid_mask=self.valid,
        )

    def frame(self, i, line=0.0, broadband=0.0, impulse=False, exposure=50_000):
        counts = 170.0 + broadband + line * (self.oxygen + 0.55 * self.nitrogen)
        if impulse:
            counts[np.argmin(abs(self.w - 777.4))] += 3400
        counts[300] = 5100.0  # known bad pixel cannot set clipping or trigger
        mono = 1_000_000_000 + i * 50_000_000
        return Frame(i, self.epoch + mono, mono, exposure, counts, mono - 52_000_000)

    def test_subtraction_pulses_and_reconstruction(self):
        with self.recorder() as rec:
            for i in range(60):
                line = {26: 60, 27: 29, 28: 75, 33: 30}.get(i, 0)
                rec.push(self.frame(i, line=line))
        (event,) = self.path.glob("events/*.h5")
        with h5py.File(event) as h:
            frames = h["frames"][:]
            self.assertEqual(
                list(frames["seq"][h["pulses"][:]["peak_index"]]), [26, 28, 33]
            )
            self.assertGreater(len(frames[frames["seq"] < 26]), 0)
            self.assertGreater(len(frames[frames["seq"] > 33]), 0)
            self.assertTrue((h["background_seq"][:] < 26).all())
            np.testing.assert_array_equal(
                h["background_counts"][:],
                np.median(h["background_raw_counts"][:], axis=0),
            )
            np.testing.assert_array_equal(
                h["excess_counts"][:], h["raw_counts"][:] - h["background_counts"][:]
            )
            self.assertFalse(frames["saturated"].any())
        with h5py.File(self.path / "session.h5") as h:
            self.assertEqual(len(h["frames"]), 60)
            self.assertTrue(h.attrs["closed_cleanly"])
            self.assertNotIn("raw_counts", h)
            self.assertEqual(len(h["quiet_checkpoints/frames"]), 1)
            f = h["quiet_checkpoints/frames"][0]
            self.assertFalse(f["triggered"])
            np.testing.assert_array_equal(
                h["quiet_checkpoints/raw_counts"][0], self.frame(int(f["seq"])).counts
            )

    def test_sky_ramp_and_one_pixel_spike(self):
        with self.recorder() as rec:
            for i in range(80):
                r = rec.push(self.frame(i, broadband=i / 2, impulse=i == 30))
                self.assertFalse(r.triggered)
        self.assertFalse(list(self.path.glob("events/*.h5")))

    def test_gaps_split_events_and_preserve_saturation(self):
        with self.recorder() as rec:
            for i in range(24):
                rec.push(self.frame(i, line=4500 if i == 23 else 0))
            result = rec.push(self.frame(25, line=100))
            self.assertEqual(result.state, "warming")
            for i in range(26, 45):
                rec.push(self.frame(i, line=40 if i == 44 else 0))
        events = sorted(self.path.glob("events/*.h5"))
        self.assertEqual(len(events), 2)
        with h5py.File(events[0]) as h:
            self.assertEqual(h.attrs["close_reason"], "time_or_exposure_discontinuity")
            self.assertTrue(h["frames"][-1]["saturated"])
        with h5py.File(events[1]) as h:
            self.assertEqual(h.attrs["close_reason"], "stopped")
        with h5py.File(self.path / "session.h5") as h:
            self.assertEqual(h["frames"][24]["seq"], 25)
            self.assertTrue(h["frames"][24]["gap_before"])

    def test_rapid_achromatic_flash(self):
        with self.recorder() as rec:
            for i in range(20):
                rec.push(self.frame(i))
            r = rec.push(self.frame(20, broadband=100))
            self.assertEqual(r.reason, "broadband")

    def test_pre_roll_overlap_does_not_duplicate_pulses(self):
        with self.recorder() as rec:
            for i in range(55):
                rec.push(self.frame(i, line=80 if i in (25, 38) else 0))
        events = sorted(self.path.glob("events/*.h5"))
        self.assertEqual(len(events), 2)
        with h5py.File(events[1]) as h:
            self.assertIn(25, h["frames"][:]["seq"])
            self.assertEqual(
                h["frames"][:]["seq"][h["pulses"][:]["peak_index"]].tolist(), [38]
            )

    def test_quiet_postroll_rearms_after_long_event(self):
        with Recorder(self.path, self.w, {}, Settings(), valid_mask=self.valid) as rec:
            for i in range(140):
                active = 30 <= i <= 90 or i == 111
                result = rec.push(self.frame(i, line=65 if active else 0))
                if i == 111:
                    self.assertTrue(result.triggered)
        events = sorted(self.path.glob("events/*.h5"))
        self.assertEqual(len(events), 2)
        with h5py.File(events[0]) as first, h5py.File(events[1]) as second:
            self.assertLess(first["background_seq"][:].max(), 30)
            self.assertGreater(second["background_seq"][:].min(), 90)
            np.testing.assert_array_equal(
                second["background_counts"][:], self.frame(100).counts
            )

    def test_stationary_line_step_rearms_for_new_flash(self):
        with Recorder(self.path, self.w, {}, Settings(), valid_mask=self.valid) as rec:
            for i in range(240):
                intensity = (70 if i >= 25 else 0) + (45 if i == 210 else 0)
                rec.push(self.frame(i, line=intensity))
        events = sorted(self.path.glob("events/*.h5"))
        self.assertEqual(len(events), 2)
        with h5py.File(events[0]) as first, h5py.File(events[1]) as second:
            self.assertEqual(first.attrs["close_reason"], "sustained_steady_level")
            self.assertLess(len(first["frames"]), 125)
            np.testing.assert_array_equal(
                second["background_counts"][:], self.frame(150, line=70).counts
            )
            self.assertEqual(
                second["frames"][:]["seq"][second["pulses"][:]["peak_index"]].tolist(),
                [210],
            )

    def test_sustained_clipping_then_dark_recovery(self):
        with Recorder(
            self.path,
            self.w,
            {"saturation_counts": 4000},
            Settings(),
            valid_mask=self.valid,
        ) as rec:
            for i in range(215):
                intensity = 4500 if 20 <= i <= 178 else (50 if i == 200 else 0)
                rec.push(self.frame(i, line=intensity))
        events = sorted(self.path.glob("events/*.h5"))
        self.assertEqual(len(events), 2)
        with h5py.File(events[0]) as first, h5py.File(events[1]) as second:
            self.assertEqual(first.attrs["close_reason"], "sustained_clipping")
            self.assertGreater(second["background_seq"][:].min(), 178)

    def test_utc_discontinuity_and_integration_change(self):
        from dataclasses import replace

        with self.recorder() as rec:
            for i in range(22):
                rec.push(self.frame(i))
            f = self.frame(22, line=100)
            rec.push(f)
            back = self.frame(23, line=100)
            r = rec.push(replace(back, utc_ns=back.utc_ns - 2_000_000_000))
            self.assertEqual(r.state, "warming")
            r = rec.push(self.frame(24, exposure=10_000))
            self.assertEqual(r.state, "warming")
        with h5py.File(self.path / "session.h5") as h:
            self.assertTrue(h["frames"][23]["wall_step"])
            self.assertTrue(h["frames"][24]["gap_before"])

    def test_real_example_recovers_each_peak(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        for name, expected in [
            ("maya", 1796404972189156900),
            ("usb650", 1796404972235708700),
        ]:
            run = self.path / name
            with np.load(examples / f"{name}_event50.npz") as x:
                with Recorder(
                    run,
                    x["wavelength_nm"],
                    {"saturation_counts": float(x["saturation_counts"])},
                    valid_mask=x["valid_mask"],
                ) as rec:
                    for i, (s, t) in enumerate(zip(x["counts"], x["utc_ns"])):
                        rec.push(
                            Frame(
                                i,
                                int(t),
                                int(t - x["utc_ns"][0]) + 10**9,
                                int(x["exposure_us"]),
                                s,
                            )
                        )
            (path,) = run.glob("events/*.h5")
            with h5py.File(path) as event:
                self.assertEqual(event["pulses"][:]["peak_utc_ns"].tolist(), [expected])
