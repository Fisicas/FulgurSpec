"""Exercise the desktop's child-process launch and native-axis event review without USB access."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from matplotlib.colors import to_hex

from fulgurspec.disk_usage import DiskTrend, sample_disk

try:
    import tkinter as tk

    from fulgurspec import appearance
    from fulgurspec.gui import Console, EventFile, completed_events, start_worker
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Desktop Tk backend is unavailable")
class FieldConsoleTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows preference registry")
    def test_windows_uses_the_app_color_setting(self):
        with patch("winreg.OpenKey"), patch("winreg.QueryValueEx") as value:
            for registry_value, expected in [
                (0, appearance.DARK),
                (1, appearance.LIGHT),
            ]:
                value.return_value = (registry_value, 4)
                self.assertEqual(appearance.system_palette(None), expected)
                self.assertEqual(value.call_args.args[1], "AppsUseLightTheme")

    def test_invalid_profile_returns_to_system(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            path = Path(tmp) / "appearance.txt"
            for broken in (b"", b"unknown color", b"\xff"):
                path.write_bytes(broken)
                self.assertEqual(appearance.read_preference(path), "System")
            appearance.save_preference(path, "Dark")
            self.assertEqual(appearance.read_preference(path), "Dark")

    def test_station_hardware_command_uses_only_its_own_trimmed_serial(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            with patch("fulgurspec.gui.subprocess.Popen") as launch:
                start_worker(tmp, "USB650", "Hardware", "  MY-SERIAL  ", 50, True, {})
            args = launch.call_args.args[0]
            self.assertEqual(args[args.index("--backend") + 1], "usb650")
            self.assertEqual(args[args.index("--serial") + 1], "MY-SERIAL")
            self.assertNotIn("--replay-file", args)

    def test_replay_command_preserves_source_serial(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            with patch("fulgurspec.gui.subprocess.Popen") as launch:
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
            with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
                console = Console(root, appearance_path=Path(tmp) / "appearance.txt")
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
                console.tabs.select(console.review)
                root.update()
                self.assertEqual(console.review.folder, run.directory)
                stored = EventFile(completed_events(run.directory)[0])
                self.assertIn(console.review.current, stored.peaks)
                native, background, excess = stored.spectra(stored.peaks[0])
                np.testing.assert_allclose(
                    (native - background)[stored.valid], excess[stored.valid]
                )
                self.assertIn("17:22:52.189 UTC", console.review.detail["text"])
                # Recolor the already-loaded frame in memory, including its legend,
                # without changing the selection or reopening an HDF5 dataset.
                with patch.object(
                    console.review.event, "spectra", side_effect=AssertionError
                ):
                    for mode, palette in [
                        ("Dark", appearance.DARK),
                        ("Light", appearance.LIGHT),
                    ]:
                        console.appearance.set(mode)
                        self.assertEqual(console.review.current, stored.peaks[0])
                        self.assertEqual(
                            to_hex(console.review.raw_axis.get_facecolor()),
                            palette.field,
                        )
                        self.assertEqual(
                            console.review.raw_axis.lines[0].get_color(), palette.text
                        )
                        self.assertEqual(
                            to_hex(
                                console.review.raw_axis.legend_.get_texts()[
                                    0
                                ].get_color()
                            ),
                            palette.text,
                        )
                        self.assertEqual(
                            console.review.excess_axis.lines[0].get_color(),
                            palette.accent,
                        )
                        self.assertEqual(
                            console.review.time_axis.xaxis.label.get_color(),
                            palette.text,
                        )
                console.review.choose_index(0)
                console.review.jump(1)
                self.assertEqual(console.review.current, stored.peaks[0])
        finally:
            if "console" in locals() and console.after_id:
                root.after_cancel(console.after_id)
            root.update_idletasks()
            root.destroy()

    def test_system_preference_and_persistent_override(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Graphical display unavailable: {exc}")
        root.withdraw()
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            path = Path(tmp) / "profile" / "appearance.txt"
            try:
                with patch.object(
                    appearance, "system_palette", return_value=appearance.DARK
                ) as os_palette:
                    console = Console(root, appearance_path=path)
                    self.assertEqual(console.appearance.get(), "System")
                    self.assertFalse(path.exists())
                    self.assertEqual(console.palette, appearance.DARK)
                    os_palette.return_value = appearance.LIGHT
                    root.after_cancel(console.after_id)
                    console.next_appearance_check = 0.0
                    console.poll()
                    self.assertEqual(console.palette, appearance.LIGHT)
                    self.assertEqual(
                        console.review.listbox.cget("background"),
                        appearance.LIGHT.field,
                    )
                    # Change the same Combobox variable that the station operator uses.
                    console.appearance_box.set("Dark")
                    os_palette.reset_mock()
                    console.refresh_appearance()
                    os_palette.assert_not_called()
                    self.assertEqual(
                        console.live_line.get_color(), appearance.DARK.accent
                    )
                    self.assertEqual(
                        console.review.listbox.cget("selectbackground"),
                        appearance.DARK.selection,
                    )
                    self.assertEqual(appearance.read_preference(path), "Dark")
                    console.appearance_box.set("System")
                    self.assertEqual(console.palette, appearance.LIGHT)
                    self.assertEqual(appearance.read_preference(path), "System")
                    console.appearance_box.set("Light")
                with patch.object(
                    appearance, "system_palette", return_value=appearance.DARK
                ):
                    self.assertEqual(appearance.read_preference(path), "Light")
                    other_station = Path(tmp) / "station-2" / "appearance.txt"
                    self.assertEqual(
                        appearance.read_preference(other_station), "System"
                    )
            finally:
                if "console" in locals() and console.after_id:
                    root.after_cancel(console.after_id)
                root.update_idletasks()
                root.destroy()
            new_root = tk.Tk()
            new_root.withdraw()
            try:
                with patch.object(
                    appearance, "system_palette", side_effect=AssertionError
                ):
                    restarted = Console(new_root, appearance_path=path)
                    self.assertEqual(restarted.appearance.get(), "Light")
                    self.assertEqual(restarted.palette, appearance.LIGHT)
            finally:
                if "restarted" in locals() and restarted.after_id:
                    new_root.after_cancel(restarted.after_id)
                new_root.update_idletasks()
                new_root.destroy()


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


def test_live_persistence_fades_and_clears_between_stations(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        import pytest

        pytest.skip(str(exc))
    root.withdraw()
    console = Console(root, appearance_path=tmp_path / "appearance.txt")
    try:
        from time import perf_counter_ns

        stamp = perf_counter_ns()
        name = console.selected.get()
        console.persistence.set("10 s")
        console.change_persistence()
        assert appearance.read_persistence(console.persistence_path) == "10 s"
        console.last_status[name] = dict(
            frames=19,
            counts=[1, 2, 1],
            wavelength_nm=[740, 777, 844],
            preview_mono_ns=stamp,
            flash_preview=dict(mono_ns=stamp - 800_000_000, counts=[1, 99, 2]),
        )
        console.draw_status()
        assert len(console.traces) == 1
        assert max(console.traces[-1][1].get_ydata()) == 99
        assert not console.live_line.get_visible()
        assert console.axis.get_xlim() == (339.85617, 1025.03414)
        console.last_status[name].update(frames=20, counts=[900, 900, 900])
        assert console.review.region.get() == "USB650 range"
        console.draw_status()
        assert len(console.traces) == 1
        console.persistence.set("Off")
        console.draw_status()
        assert not console.traces and len(console.axis.lines) == 1
        assert console.live_line.get_visible()
        console.persistence.set("1 s")
        console.selected.set("USB650")
        console.draw_status()
        assert len(console.live_line.get_xdata()) == 0
    finally:
        root.after_cancel(console.after_id)
        root.update_idletasks()
        root.destroy()
