"""Exercise the desktop's child-process launch and native-axis event review without USB access."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from lightningkeeper.disk_usage import DiskTrend, sample_disk

try:
    import tkinter as tk

    from lightningkeeper.gui import Console, EventFile, completed_events, start_worker
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Desktop Tk backend is unavailable")
class FieldConsoleTests(unittest.TestCase):
    def test_station_hardware_command_uses_only_its_own_trimmed_serial(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            with patch("lightningkeeper.gui.subprocess.Popen") as launch:
                start_worker(tmp, "USB650", "Hardware", "  MY-SERIAL  ", 50, True, {})
            args = launch.call_args.args[0]
            self.assertEqual(args[args.index("--backend") + 1], "usb650")
            self.assertEqual(args[args.index("--serial") + 1], "MY-SERIAL")
            self.assertNotIn("--replay-file", args)

    def test_replay_command_preserves_source_serial(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            with patch("lightningkeeper.gui.subprocess.Popen") as launch:
                run = start_worker(
                    tmp,
                    "USB650",
                    "Recorded example",
                    "a-hardware-serial",
                    50,
                    True,
                    {"station": "test"},
                )
            args = launch.call_args.args[0]
            self.assertNotIn("--serial", args)
            self.assertEqual(
                Path(args[args.index("--replay-file") + 1]).name, "usb650_event50.npz"
            )
            self.assertIn("--spool", args)
            self.assertFalse(run.stop_file.exists())

    def test_review_recorded_flash(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Graphical display unavailable: {exc}")
        root.withdraw()
        try:
            console = Console(root)
            with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
                console.base.set(tmp)
                name = "Maya2000Pro"
                console.channels[name]["mode"].set("Recorded example")
                console.mode_changed(name)
                console.start(name)
                run = console.runs[name]
                self.assertEqual(
                    run.process.wait(timeout=30), 0, run.log.read_text(encoding="utf-8")
                )
                state = json.loads(
                    (run.directory / "status.json").read_text(encoding="utf-8")
                )
                self.assertEqual(state["events"], 1)
                self.assertEqual(state["frames"], 180)
                console.open_channel(name)
                stored = EventFile(completed_events(run.directory)[0])
                self.assertIn(console.review.current, stored.peaks)
                native, background, excess = stored.spectra(stored.peaks[0])
                np.testing.assert_allclose(
                    (native - background)[stored.valid], excess[stored.valid]
                )
                self.assertIn("17:22:52.189 UTC", console.review.detail["text"])
                console.review.choose_index(0)
                console.review.jump(1)
                self.assertEqual(console.review.current, stored.peaks[0])
        finally:
            if "console" in locals() and console.after_id:
                root.after_cancel(console.after_id)
            root.destroy()


class DiskStatusTests(unittest.TestCase):
    def test_space_estimate_combines_active_stations_and_resets_for_a_changed_run(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            base = Path(tmp)
            maya, usb = base / "maya", base / "usb"
            for run in (maya, usb):
                (run / "events").mkdir(parents=True)
                (run / "scratch.h5").touch()
            trend = DiskTrend()
            first = sample_disk(base / "not-created-yet", (maya, usb))
            self.assertGreater(first.free_bytes, 0)
            self.assertIn("measuring", trend.describe(first, 0))
            for run in (maya, usb):
                with (run / "scratch.h5").open("r+b") as scratch:
                    scratch.truncate(2_000_000)
            (maya / "events" / "event_000001.h5").write_bytes(b"x" * 100)
            later = sample_disk(base, (maya, usb))
            self.assertEqual(later.bytes_written, 4_000_100)
            estimate = trend.describe(later, 60)
            self.assertIn("0.24 GB/h", estimate)
            self.assertIn("2 local recorder", estimate)
            self.assertIn("measuring", trend.describe(sample_disk(base, (usb,)), 75))


if __name__ == "__main__":
    unittest.main()
