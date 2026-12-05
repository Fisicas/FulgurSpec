"""Associate manually picked PCM WAV onsets with every compatible optical pulse."""

import argparse
from bisect import bisect_right
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
import wave

from .pair import read_pulses


NS = 1_000_000_000


@dataclass(frozen=True)
class Anchor:
    sample: int
    utc_ns: int
    error_ns: int


def _number(text, *, positive=False):
    n = float(text)
    if not math.isfinite(n) or (positive and n < 0):
        raise ValueError(f"Invalid numeric value {text!r}")
    return n


def _utc(row):
    if row.get("utc_ns", "").strip():
        return int(row["utc_ns"])
    t = datetime.fromisoformat(row["utc"].strip().replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("UTC anchor must specify Z or a UTC offset")
    dt = t.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return ((dt.days * 86400 + dt.seconds) * 1_000_000 + dt.microseconds) * 1000


def _rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sample_time(sample, anchors, rate, drift_ppm):
    """Return UTC, conditional error radius, and apparent rate for this clock segment."""
    locations = [a.sample for a in anchors]
    if len(anchors) == 1:
        a = anchors[0]
        slope = NS / rate
        offset = (sample - a.sample) * slope
        return (
            a.utc_ns + round(offset),
            math.ceil(a.error_ns + abs(offset) * drift_ppm / 1e6),
            rate,
        )
    left = min(max(bisect_right(locations, sample) - 1, 0), len(anchors) - 2)
    a, b = anchors[left : left + 2]
    span = b.sample - a.sample
    slope = (b.utc_ns - a.utc_ns) / span
    weight = (sample - a.sample) / span
    nominal = a.utc_ns + round((sample - a.sample) * slope)
    # Worst-case time error from both anchors, including extrapolation.
    anchor_error = abs(1 - weight) * a.error_ns + abs(weight) * b.error_ns
    near_ns = min(abs(sample - a.sample), abs(sample - b.sample)) * slope
    return nominal, math.ceil(anchor_error + near_ns * drift_ppm / 1e6), NS / slope


def associate(
    wav_path,
    anchor_path,
    pick_path,
    stations,
    output,
    speeds,
    delay=(0.0, 60.0),
    drift_ppm=100.0,
):
    low_speed, high_speed = map(_number, speeds)
    min_delay, max_delay = map(_number, delay)
    drift_ppm = _number(drift_ppm, positive=True)
    if not 0 < low_speed <= high_speed or not 0 <= min_delay <= max_delay:
        raise ValueError(
            "Require ordered positive sound speeds and nonnegative delay window"
        )
    with wave.open(str(wav_path), "rb") as audio:
        rate, n_frames = audio.getframerate(), audio.getnframes()
        frame_bytes = audio.getsampwidth() * audio.getnchannels()
        if audio.getcomptype() != "NONE" or n_frames <= 0 or rate <= 0:
            raise ValueError("Expected finalized uncompressed PCM audio")
        audio.setpos(n_frames - 1)
        if len(audio.readframes(1)) != frame_bytes:
            raise ValueError("Audio data ends before its declared length")
    anchors = sorted(
        [
            Anchor(
                int(r["sample"]),
                _utc(r),
                math.ceil(_number(r["uncertainty_ms"], positive=True) * 1e6),
            )
            for r in _rows(anchor_path)
        ],
        key=lambda a: a.sample,
    )
    if not anchors or not 0 <= anchors[0].sample <= anchors[-1].sample < n_frames:
        raise ValueError("At least one in-file audio UTC anchor is required")
    if any(
        b.sample <= a.sample or b.utc_ns <= a.utc_ns
        for a, b in zip(anchors, anchors[1:])
    ):
        raise ValueError("Anchor samples and times must increase strictly")
    pulses = []
    station_info = {}
    for label, run, correction_ms, error_ms in stations:
        if not label or label in station_info:
            raise ValueError("Use a unique nonempty label per station")
        if not (Path(run) / "events").is_dir():
            raise FileNotFoundError(f"Missing events directory in {run}")
        correction_ms, error_ms = (
            _number(correction_ms),
            _number(error_ms, positive=True),
        )
        station_info[label] = (correction_ms, error_ms)
        pulses.extend(read_pulses(run, label, round(correction_ms * 1e6)))
    if not station_info:
        raise ValueError("At least one optical station is required")
    picks = _rows(pick_path)
    if not picks:
        raise ValueError("At least one onset pick is required")
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    common = dict(
        wav_file=Path(wav_path).name,
        wav_sha256=_sha(wav_path),
        wav_frames=n_frames,
        header_rate_hz=rate,
        anchors_sha256=_sha(anchor_path),
        picks_sha256=_sha(pick_path),
        n_anchors=len(anchors),
        residual_clock_drift_bound_ppm=drift_ppm,
        delay_window_min_s=min_delay,
        delay_window_max_s=max_delay,
        speed_min_m_s=low_speed,
        speed_max_m_s=high_speed,
    )
    rows = []
    optical_counts = Counter()
    for num, r in enumerate(picks, 1):
        sample = int(r["sample"])
        if not 0 <= sample < n_frames:
            raise ValueError(f"Onset sample {sample} outside WAV")
        audio_utc, clock_error, effective_rate = sample_time(
            sample, anchors, rate, drift_ppm
        )
        pick_error_ms = _number(r["uncertainty_ms"], positive=True)
        # Include half a sample interval for the quantization of a manual onset.
        total = clock_error + math.ceil(NS / (2 * effective_rate) + pick_error_ms * 1e6)
        pick = dict(
            pick_id=num,
            label=r.get("label", ""),
            sample=sample,
            audio_utc_ns=audio_utc,
            segment_rate_hz=effective_rate,
            pick_uncertainty_ms=pick_error_ms,
            audio_clock_bound_ms=clock_error / 1e6,
            total_audio_bound_ms=total / 1e6,
        )
        candidates = []
        for p in pulses:
            correction, err_ms = station_info[p.station]
            err_ns = math.ceil(err_ms * 1e6)
            lo = (audio_utc - total - p.end - err_ns) / NS
            hi = (audio_utc + total - p.start + err_ns) / NS
            if hi < min_delay or lo > max_delay:
                continue
            # Bound distance by the intersection with the explicit association window.
            usable_lo, usable_hi = max(lo, min_delay), min(hi, max_delay)
            optical_counts[p] += 1
            candidates.append(
                dict(
                    **pick,
                    station=p.station,
                    event=p.event,
                    pulse=p.number,
                    optical_start_utc_ns=p.start,
                    optical_end_utc_ns=p.end,
                    optical_peak_return_utc_ns=p.peak,
                    station_clock_correction_ms=correction,
                    optical_timing_bound_ms=err_ms,
                    delay_lower_s=lo,
                    delay_upper_s=hi,
                    distance_min_m=usable_lo * low_speed,
                    distance_max_m=usable_hi * high_speed,
                )
            )
        if candidates:
            for match in candidates:
                match.update(
                    status="candidate", optical_candidates_for_pick=len(candidates)
                )
            rows.extend(candidates)
        else:
            rows.append(
                dict(**pick, status="pick_unmatched", optical_candidates_for_pick=0)
            )
    lookup = {(p.station, p.event, p.number): p for p in pulses}
    for row in rows:
        if row["status"] == "candidate":
            identity = row["station"], row["event"], row["pulse"]
            row["picks_for_optical_pulse"] = optical_counts[lookup[identity]]
    for p in pulses:
        if not optical_counts[p]:
            correction, err_ms = station_info[p.station]
            rows.append(
                dict(
                    status="optical_unmatched",
                    station=p.station,
                    event=p.event,
                    pulse=p.number,
                    optical_start_utc_ns=p.start,
                    optical_end_utc_ns=p.end,
                    optical_peak_return_utc_ns=p.peak,
                    station_clock_correction_ms=correction,
                    optical_timing_bound_ms=err_ms,
                    picks_for_optical_pulse=0,
                )
            )
    columns = (
        "status pick_id label sample audio_utc_ns segment_rate_hz pick_uncertainty_ms audio_clock_bound_ms "
        "total_audio_bound_ms station event pulse optical_start_utc_ns optical_end_utc_ns optical_peak_return_utc_ns "
        "station_clock_correction_ms optical_timing_bound_ms optical_candidates_for_pick picks_for_optical_pulse "
        "delay_lower_s delay_upper_s distance_min_m distance_max_m"
    ).split()
    with output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns + list(common))
        writer.writeheader()
        writer.writerows({**r, **common} for r in rows)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", required=True, type=Path)
    parser.add_argument(
        "--anchors", required=True, type=Path, help="CSV sample,utc,uncertainty_ms"
    )
    parser.add_argument(
        "--picks", required=True, type=Path, help="CSV sample,uncertainty_ms,label"
    )
    parser.add_argument(
        "--station",
        required=True,
        action="append",
        nargs=4,
        metavar=("NAME", "RUN", "CORRECTION_MS", "ERROR_MS"),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--sound-speed", nargs=2, type=float, metavar=("LOW_M_S", "HIGH_M_S")
    )
    group.add_argument(
        "--temperature-c",
        nargs=2,
        type=float,
        metavar=("LOW_C", "HIGH_C"),
        help="dry still-air temperature bounds",
    )
    parser.add_argument(
        "--delay", nargs=2, type=float, default=(0.0, 60.0), metavar=("MIN_S", "MAX_S")
    )
    parser.add_argument(
        "--drift-ppm",
        type=float,
        default=100.0,
        help="assumed residual audio-clock rate error bound",
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    speeds = args.sound_speed
    if args.temperature_c is not None:
        if min(args.temperature_c) <= -273.15:
            parser.error("Temperature must exceed absolute zero")
        speeds = [math.sqrt(1.4 * 287.05 * (t + 273.15)) for t in args.temperature_c]
    n = associate(
        args.wav,
        args.anchors,
        args.picks,
        args.station,
        args.output,
        speeds,
        args.delay,
        args.drift_ppm,
    )
    print(f"Wrote {n} rows to {args.output}")


if __name__ == "__main__":
    main()
