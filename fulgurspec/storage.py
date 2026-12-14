"""Native event spectra and lightweight per-frame coverage, one instrument per directory."""

from collections import deque
from dataclasses import asdict, replace
import json
from pathlib import Path

import h5py
import numpy as np

from .detector import Detector, Settings


FRAME_DTYPE = np.dtype(
    [
        ("seq", "<i8"),
        ("utc_ns", "<i8"),
        ("mono_ns", "<i8"),
        ("read_start_mono_ns", "<i8"),
        ("exposure_us", "<i8"),
        ("score", "<f8"),
        ("triggered", "?"),
        ("saturated", "?"),
        ("reason", "S16"),
        ("gap_before", "?"),
        ("wall_step", "?"),
        ("state", "S12"),
        ("event_id", "<i8"),
    ]
)
PULSE_DTYPE = np.dtype(
    [
        ("first_index", "<i8"),
        ("peak_index", "<i8"),
        ("last_index", "<i8"),
        ("peak_utc_ns", "<i8"),
        ("peak_score", "<f8"),
    ]
)


def _table(group, name, dtype, width=None):
    tail = () if width is None else (width,)
    return group.create_dataset(
        name,
        shape=(0,) + tail,
        maxshape=(None,) + tail,
        chunks=(64 if width is None else 8,) + tail,
        dtype=dtype,
    )


def _write_rows(table, first, rows):
    if len(rows):
        table.resize(first + len(rows), axis=0)
        table[first:] = rows


def _entry(frame, result, gap=False, wall_step=False):
    return (
        frame.seq,
        frame.utc_ns,
        frame.mono_ns,
        frame.read_start_mono_ns if frame.read_start_mono_ns is not None else -1,
        frame.exposure_us,
        result.score,
        result.triggered,
        result.saturated,
        result.reason,
        gap,
        wall_step,
        result.state,
        result.event_id or 0,
    )


def _pulse_batches(table, valley_fraction, event_id):
    """Scan even a long event in bounded chunks, carrying peaks across chunk boundaries."""
    first = None
    peak = valley = peak_utc = 0
    peak_score = valley_score = 0.0
    for offset in range(0, len(table), 4096):
        pulses = []
        for index, row in enumerate(table[offset : offset + 4096], offset):
            # Context retained from the previous event can contain its own triggers.
            if not row["triggered"] or row["event_id"] != event_id:
                if first is not None:
                    pulses.append((first, peak, index - 1, peak_utc, peak_score))
                    first = None
                continue
            score = float(row["score"])
            if first is None:
                first = peak = valley = index
                peak_score = valley_score = score
                peak_utc = row["utc_ns"]
            elif valley > peak and valley_score < valley_fraction * min(
                peak_score, score
            ):
                pulses.append((first, peak, valley, peak_utc, peak_score))
                first, peak, valley = valley + 1, index, index
                peak_score = valley_score = score
                peak_utc = row["utc_ns"]
            elif score >= peak_score:
                peak = valley = index
                peak_score = valley_score = score
                peak_utc = row["utc_ns"]
            elif valley == peak or score < valley_score:
                valley, valley_score = index, score
        if pulses:
            yield np.array(pulses, dtype=PULSE_DTYPE)
    if first is not None:
        yield np.array(
            [(first, peak, len(table) - 1, peak_utc, peak_score)], dtype=PULSE_DTYPE
        )


class Recorder:
    """Push one completed read at a time. Completed event files can be opened independently."""

    def __init__(
        self, directory, wavelengths_nm, metadata, settings=None, *, valid_mask=None
    ):
        self.directory = Path(directory)
        self.covered_dark = None
        self.settings = settings if settings is not None else Settings()
        wl = np.array(wavelengths_nm, dtype=float, copy=True)
        mask = (
            np.ones(wl.shape, dtype=bool)
            if valid_mask is None
            else np.array(valid_mask, dtype=bool)
        )
        threshold = metadata.get("saturation_counts")
        limit = float(threshold) if threshold is not None else np.inf
        if np.isnan(limit) or limit <= 0:
            raise ValueError("saturation_counts must be positive")
        self.detector = Detector(wl, mask, self.settings, limit)
        self._metadata_json = json.dumps(metadata, ensure_ascii=False, allow_nan=False)
        self._settings_json = json.dumps(asdict(self.settings), allow_nan=False)
        self.directory.mkdir(parents=True, exist_ok=True)
        if any(self.directory.iterdir()):
            raise FileExistsError(
                f"Select a new or empty run directory: {self.directory}"
            )
        self.events_dir = self.directory / "events"
        self.events_dir.mkdir()
        self._session = h5py.File(self.directory / "session.h5", "x")
        self._annotate(self._session)
        self._session.attrs["closed_cleanly"] = False
        _table(self._session, "frames", FRAME_DTYPE)
        checkpoints = self._session.create_group("quiet_checkpoints")
        checkpoints.attrs["description"] = (
            "Occasional accepted quiet frames on the session wavelength_nm axis and valid_mask"
        )
        _table(checkpoints, "frames", FRAME_DTYPE)
        _table(checkpoints, "raw_counts", np.float64, len(wl))
        self._session.flush()
        self._history = deque(maxlen=self.settings.max_history_frames)
        self._tail = deque(maxlen=self.settings.max_history_frames)
        self._recovery = deque(maxlen=self.settings.max_history_frames)
        self._session_rows = []
        self._session_written = 0
        self._event_rows = []
        self._event = None
        self._event_bg = None
        self._next_event = 1
        self._last = None
        self._last_hit = self._last_flush = None
        self._last_checkpoint = None
        self._closed = False

    def _annotate(self, h):
        h.attrs["schema_version"] = 1
        h.attrs["metadata_json"] = self._metadata_json
        h.attrs["settings_json"] = self._settings_json
        h.attrs["time_basis"] = (
            "utc_ns and mono_ns are host read returns; exact integration edges unknown"
        )
        h.attrs["counts_convention"] = (
            "native per scan as delivered by driver; excess_counts = raw_counts - background_counts"
        )
        h.create_dataset("wavelength_nm", data=self.detector.wavelength)
        h.create_dataset("valid_mask", data=self.detector.good)
        h.create_dataset("line_centers_nm", data=self.detector.lines)
        if self.detector.meteor:
            h.attrs["line_components_nm_json"] = json.dumps(self.detector.components)
            h.attrs["metal_templates_json"] = json.dumps(self.detector.metals)
            h.attrs["line_scores_kind"] = (
                "single frame, including at multiframe triggers"
            )

    @property
    def background(self):
        return (
            self._event_bg
            if self._event is not None
            else self.detector.median_spectrum()
        )

    def _open_event(self, frame):
        event_id = self._next_event
        self._next_event += 1
        self._path = self.events_dir / f"event_{event_id:06d}.h5.partial"
        self._event = h5py.File(self._path, "x")
        self._event_start_mono = frame.mono_ns
        self._last_level_check = frame.mono_ns
        self._tail.clear()
        self._recovery.clear()
        self._event_written = 0
        h = self._event
        self._annotate(h)
        quiet = [item[0] for item in self.detector.quiet]
        self._event_bg = self.detector.median_spectrum().copy()
        h.attrs.update(
            event_id=event_id,
            trigger_utc_ns=frame.utc_ns,
            background_n=len(quiet),
            background_method="per-pixel median of accepted frames before first trigger; frozen through post-roll",
            pulse_definition="contiguous triggered frames; split at a sampled valley below configured fraction of both peaks",
        )
        if self.covered_dark is not None:
            h.create_dataset("covered_dark_counts", data=self.covered_dark)
        h.create_dataset("background_counts", data=self._event_bg)
        h.create_dataset(
            "background_raw_counts",
            data=np.stack([x.counts for x in quiet]),
            compression="lzf",
        )
        for field in ("seq", "utc_ns", "mono_ns", "exposure_us"):
            h.create_dataset(
                "background_" + field, data=[getattr(x, field) for x in quiet]
            )
        _table(h, "frames", FRAME_DTYPE)
        _table(h, "line_scores", np.float32, len(self.detector.lines))
        for label in ("raw_counts", "excess_counts"):
            _table(h, label, np.float64, len(self.detector.wavelength))
        for previous, result, row in self._history:
            self._event_rows.append((previous.counts, result.line_scores, row))
        h.flush()
        return event_id

    def _flush(self):
        if self._event is not None and self._event_rows:
            values, scores, rows = zip(*self._event_rows)
            raw = np.stack(values)
            h = self._event
            entries = np.array(list(rows), dtype=FRAME_DTYPE)
            _write_rows(h["raw_counts"], self._event_written, raw)
            _write_rows(h["excess_counts"], self._event_written, raw - self._event_bg)
            _write_rows(h["line_scores"], self._event_written, np.stack(scores))
            _write_rows(h["frames"], self._event_written, entries)
            h.flush()
            self._event_written += len(rows)
            self._event_rows.clear()
        if self._session_rows:
            _write_rows(
                self._session["frames"],
                self._session_written,
                np.asarray(self._session_rows, dtype=FRAME_DTYPE),
            )
            self._session.flush()
            self._session_written += len(self._session_rows)
            self._session_rows.clear()

    def _finish(self, reason):
        if self._event is None:
            return
        self._flush()
        h = self._event
        pulses = _table(h, "pulses", PULSE_DTYPE)
        for batch in _pulse_batches(
            h["frames"], self.settings.pulse_valley_fraction, h.attrs["event_id"]
        ):
            _write_rows(pulses, len(pulses), batch)
        h.attrs["close_reason"] = reason
        h.close()
        self._event = self._event_bg = None
        self._path.rename(self._path.with_suffix(""))

    def _track_event_tail(self, frame, result):
        detector = self.detector
        measured = frame, detector.last_features
        self._tail.append((*measured, result.saturated))
        if result.triggered:
            self._recovery.clear()
        elif detector.returned_to_background:
            self._recovery.append(measured)
        for history in (self._tail, self._recovery):
            while (
                history
                and frame.mono_ns - history[0][0].mono_ns
                > self.settings.background_s * 1e9
            ):
                history.popleft()

    def _sustained_level(self, frame):
        """After prolonged activity, identify a steady replacement background or clipped detector."""
        age_ns = frame.mono_ns - self._event_start_mono
        if (
            age_ns < self.settings.sustained_level_s * 1e9
            or frame.mono_ns - self._last_level_check < 500_000_000
        ):
            return
        self._last_level_check = frame.mono_ns
        if (
            len(self._tail) < self.settings.min_background_frames
            or frame.mono_ns - self._tail[0][0].mono_ns
            < 0.8 * self.settings.background_s * 1e9
        ):
            return
        if all(saturated for _, _, saturated in self._tail):
            self._finish("sustained_clipping")
            self.detector.reset()
            return
        if any(saturated for _, _, saturated in self._tail):
            return
        # Examine the full excursion of every feature in the recent window,
        # including single-frame pulses. Allow typical noise at the new level.
        features = np.stack([value for _, value, _ in self._tail])
        center = np.median(features, axis=0)
        spread = np.maximum(
            self.detector.last_sigma, 1.4826 * np.median(abs(features - center), axis=0)
        )
        spread = np.minimum(spread, self.detector.last_sigma * 2)
        if np.all(np.ptp(features, axis=0) <= 8 * spread):
            self._finish("sustained_steady_level")
            self.detector.reset()
            self.detector.quiet.extend((f, features) for f, features, _ in self._tail)

    def push(self, frame):
        if self._closed:
            raise RuntimeError("Recorder is closed")
        counts = np.array(frame.counts, dtype=float, copy=True)
        if (
            counts.shape != self.detector.wavelength.shape
            or not np.isfinite(counts[self.detector.good]).all()
        ):
            raise ValueError(
                "Frame differs from the native axis or has nonfinite unmasked samples"
            )
        if frame.exposure_us <= 0 or (
            frame.read_start_mono_ns is not None
            and frame.read_start_mono_ns > frame.mono_ns
        ):
            raise ValueError("Invalid exposure or read-start timestamp")
        frame = replace(frame, counts=counts)
        gap = wall_step = False
        if self._last is not None:
            prev = self._last
            elapsed = frame.mono_ns - prev.mono_ns
            if frame.seq <= prev.seq or elapsed <= 0:
                raise ValueError(
                    "Frame sequence and monotonic returns must strictly increase"
                )
            gap = (
                frame.seq != prev.seq + 1
                or elapsed > max(125_000_000, 4 * prev.exposure_us * 1000)
                or frame.exposure_us != prev.exposure_us
            )
            wall_step = abs(frame.utc_ns - prev.utc_ns - elapsed) > 100_000_000
            if gap or wall_step:
                self._finish("time_or_exposure_discontinuity")
                self.detector.reset()
                self._history.clear()
        if (
            self._event is not None
            and frame.mono_ns - self._last_hit > self.settings.post_s * 1e9
        ):
            self._finish("post_roll")
            self.detector.quiet.extend(self._recovery)
        while (
            self._history
            and frame.mono_ns - self._history[0][0].mono_ns > self.settings.pre_s * 1e9
        ):
            self._history.popleft()
        result = self.detector.evaluate(frame, self._event is not None)
        if result.triggered:
            self._last_hit = frame.mono_ns
            if self._event is None:
                self._open_event(frame)
        if self._event is not None:
            result = replace(result, state="event", event_id=self._next_event - 1)
        row = _entry(frame, result, gap, wall_step)
        self._session_rows.append(row)
        cadence = self.settings.quiet_checkpoint_s
        if (
            cadence
            and result.state == "armed"
            and self.detector.quiet
            and self.detector.quiet[-1][0].seq == frame.seq
        ):
            if (
                self._last_checkpoint is None
                or frame.mono_ns - self._last_checkpoint >= cadence * 1e9
            ):
                qa = self._session["quiet_checkpoints"]
                index = len(qa["frames"])
                _write_rows(qa["raw_counts"], index, counts[None, :])
                _write_rows(qa["frames"], index, np.array([row], dtype=FRAME_DTYPE))
                self._last_checkpoint = frame.mono_ns
        if self._event is not None:
            self._event_rows.append((counts, result.line_scores, row))
            self._track_event_tail(frame, result)
        self._history.append((frame, result, row))
        if (
            self._last_flush is None
            or frame.mono_ns - self._last_flush >= 1_000_000_000
            or len(self._session_rows) >= 128
            or (
                result.triggered and self._event.attrs["trigger_utc_ns"] == frame.utc_ns
            )
        ):
            self._flush()
            self._last_flush = frame.mono_ns
        if self._event is not None and result.triggered:
            self._sustained_level(frame)
        self._last = frame
        return result

    def close(self, reason="stopped"):
        if self._closed:
            return
        try:
            self._finish(reason)
            self._flush()
            self._session.attrs["closed_cleanly"] = reason not in (
                "error",
                "device_error",
            )
            self._session.attrs["close_reason"] = reason
        finally:
            if self._event is not None:
                self._event.close()
            self._session.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close("error" if exc_type else "stopped")
