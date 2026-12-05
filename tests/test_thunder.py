import csv
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from lightningkeeper.detector import Frame, Settings
from lightningkeeper.storage import Recorder
from lightningkeeper.thunder import Anchor, associate, sample_time


class ThunderTests(unittest.TestCase):
    def test_clock_segment_interpolation_and_extrapolation(self):
        epoch = 1_800_000_000_000_000_000
        a = Anchor(1000, epoch, 3_000_000)
        b = Anchor(2000, epoch + 1_000_200_000, 5_000_000)
        t, err, rate = sample_time(1500, [a, b], 1000, 100)
        self.assertEqual(t, epoch + 500_100_000)
        self.assertAlmostEqual(rate, 999.8000399920016)
        self.assertEqual(err, 4_050_010)
        t, extrap_error, _ = sample_time(3000, [a, b], 1000, 100)
        self.assertEqual(t, epoch + 2_000_400_000)
        self.assertGreater(extrap_error, 2 * b.error_ns)
        t, single_error, _ = sample_time(2000, [a], 1000, 100)
        self.assertEqual(t, epoch + 1_000_000_000)
        self.assertEqual(single_error, 3_100_000)

    def test_end_to_end_ambiguity_and_unmatched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "mic.wav"
            with wave.open(str(wav), "wb") as h:
                h.setparams((2, 2, 8000, 0, "NONE", "uncompressed"))
                h.writeframes(bytes(12 * 8000 * 4))
            epoch = 1_800_000_000_000_000_000
            axis = np.arange(700.0, 901.0, 0.5)
            line = np.exp(-4 * np.log(2) * ((axis - 777.417) / 1.8) ** 2)
            with Recorder(root / "run", axis, {}, Settings(post_s=0.5)) as rec:
                for i in range(180):
                    rec.push(
                        Frame(
                            i,
                            epoch + i * 50_000_000,
                            i * 50_000_000,
                            50_000,
                            50 + line * (40 if i in (30, 36, 164) else 0),
                        )
                    )
            anchors = root / "anchors.csv"
            picks = root / "picks.csv"
            anchors.write_text(
                f"sample,utc_ns,uncertainty_ms\n0,{epoch},4\n80000,{epoch + 10_000_000_000},4\n"
            )
            picks.write_text(
                "sample,uncertainty_ms,label\n36000,10,thunder\n3200,20,unknown\n"
            )
            out = root / "matches.csv"
            stations = [("station", root / "run", 50.0, 10.0)]
            n = associate(
                wav, anchors, picks, stations, out, (340.0, 345.0), (1.0, 4.0), 0.0
            )
            self.assertEqual(n, 4)
            with out.open(newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(
                [r["status"] for r in rows],
                ["candidate", "candidate", "pick_unmatched", "optical_unmatched"],
            )
            self.assertEqual(rows[0]["optical_candidates_for_pick"], "2")
            self.assertEqual(rows[0]["picks_for_optical_pulse"], "1")
            self.assertAlmostEqual(
                float(rows[0]["delay_lower_s"]), 2.95 - 0.0240625, places=8
            )
            self.assertAlmostEqual(
                float(rows[0]["distance_max_m"]), (3.0 + 0.0240625) * 345, places=5
            )
            self.assertEqual(len(rows[0]["wav_sha256"]), 64)
            with self.assertRaises(FileExistsError):
                associate(wav, anchors, picks, stations, out, (340.0, 345.0))
            picks.write_text("sample,uncertainty_ms\n96000,20\n")
            with self.assertRaisesRegex(ValueError, "outside WAV"):
                associate(
                    wav, anchors, picks, stations, root / "bad.csv", (340.0, 345.0)
                )
            self.assertFalse((root / "bad.csv").exists())
