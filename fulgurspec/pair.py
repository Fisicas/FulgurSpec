"""Recover both station spectra around the union of separately triggered pulse intervals."""

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
import json
from pathlib import Path
import warnings

import h5py
import numpy as np


@dataclass(frozen=True)
class Pulse:
    station: str
    event: str
    number: int
    start: int
    end: int
    peak: int


def read_pulses(run, station, correction_ns=0):
    """Add correction to host UTC. Exposure edges are nominal read-return minus integration."""
    result = []
    for path in sorted((Path(run) / "events").glob("event_*.h5")):
        with h5py.File(path, "r") as f:
            frames = f["frames"]
            if "close_reason" not in f.attrs or f.attrs["close_reason"] in (
                "error",
                "device_error",
            ):
                raise ValueError(f"Incomplete event file {path.name}")
            for number, pulse in enumerate(f["pulses"], 1):
                first_i, peak_i, last_i = [
                    int(pulse[k]) for k in ("first_index", "peak_index", "last_index")
                ]
                if not 0 <= first_i <= peak_i <= last_i < len(frames):
                    raise ValueError(f"Invalid pulse indexes in {path.name}")
                peak = frames[peak_i]
                if not peak["triggered"] or int(peak["utc_ns"]) != int(
                    pulse["peak_utc_ns"]
                ):
                    raise ValueError(
                        f"Pulse peak disagrees with the source frame in {path.name}"
                    )
                first = frames[first_i]
                # An integrated trigger is timed at its last contributing read.
                # Include all contributing scans before selecting partner controls.
                reason = first["reason"].decode("ascii")
                if reason.startswith("met_"):
                    span = int(reason.rsplit("_", 1)[1])
                    if span not in (1, 2, 4, 8, 16) or span > first_i + 1:
                        raise ValueError(f"Missing trigger history in {path.name}")
                    first = frames[first_i + 1 - span]
                start = int(first["utc_ns"]) - int(first["exposure_us"]) * 1000
                end = int(frames[pulse["last_index"]]["utc_ns"])
                if end < start:
                    raise ValueError(
                        f"Clock reversal inside {path.name} pulse {number}"
                    )
                result.append(
                    Pulse(
                        station,
                        path.stem,
                        number,
                        start + correction_ns,
                        end + correction_ns,
                        int(pulse["peak_utc_ns"]) + correction_ns,
                    )
                )
    return result


def clusters(pulses, margin_ns):
    groups = []
    for p in sorted(pulses, key=lambda pulse: pulse.start):
        if groups and p.start <= groups[-1][1] + margin_ns:
            members = groups[-1][2]
            members.append(p)
            groups[-1] = (groups[-1][0], max(p.end, groups[-1][1]), members)
        else:
            groups.append((p.start, p.end, [p]))
    return groups


class Station:
    def __init__(self, stack, directory, offset_ns):
        session = stack.enter_context(h5py.File(directory / "session.h5", "r"))
        self.scratch = stack.enter_context(h5py.File(directory / "scratch.h5", "r"))
        if not self.scratch.attrs["complete"] or not session.attrs["closed_cleanly"]:
            raise ValueError(
                "Pair extraction requires cleanly closed scratch and session files"
            )
        self.rows = self.scratch["frames"][:]
        self.coverage = session["frames"][:]
        n = len(self.rows)
        pixels = len(session["wavelength_nm"])
        if (
            int(self.scratch.attrs["committed"]) != n
            or len(self.coverage) != n
            or (
                "counts" in self.scratch and self.scratch["counts"].shape != (n, pixels)
            )
            or (n and "counts" not in self.scratch)
            or any(
                not np.array_equal(self.rows[key], self.coverage[key])
                for key in self.rows.dtype.names
            )
            or any(
                not np.array_equal(self.scratch[key][:], session[key][:])
                for key in ("wavelength_nm", "valid_mask")
            )
            or json.loads(self.scratch.attrs["metadata_json"])
            != json.loads(session.attrs["metadata_json"])
        ):
            raise ValueError(
                "Scratch and session metadata, detector axis, mask or frame records disagree"
            )
        if (
            np.any(np.diff(self.rows["seq"]) <= 0)
            or np.any(np.diff(self.rows["mono_ns"]) <= 0)
            or np.any(self.rows["exposure_us"] <= 0)
        ):
            raise ValueError(
                "Invalid sequence, monotonic timing or exposure in source run"
            )
        local_events = directory / "events"
        if list(local_events.glob("*.partial")):
            raise ValueError(f"Unfinalized local event file in {local_events}")
        event_files = {p.name for p in local_events.glob("event_*.h5")}
        expected = {
            f"event_{i:06d}.h5" for i in np.unique(self.coverage["event_id"]) if i > 0
        }
        if event_files != expected:
            raise ValueError(
                f"Local event files disagree with the session event index in {directory}"
            )
        self.settings = json.loads(session.attrs["settings_json"])
        self.offset_ns = offset_ns
        self.ends = self.rows["utc_ns"] + offset_ns
        self.starts = self.ends - self.rows["exposure_us"] * 1000

    def select(self, start, end, margin, padding):
        indices = np.flatnonzero(
            (self.starts <= end + padding) & (self.ends >= start - padding)
        )
        controls = np.empty(0, dtype=int)
        if not len(indices):
            return indices, controls
        # Exclude frames overlapping the earliest allowed onset. Increasing the
        # displayed pre-roll must not push the scientific background further away.
        boundary = start - margin
        quiet = (
            ~self.coverage["triggered"]
            & ~self.coverage["saturated"]
            & (self.coverage["event_id"] == 0)
        )
        reference_us = self.rows["exposure_us"][indices[0]]
        earliest = boundary - round(self.settings["background_s"] * 1e9)
        controls = np.flatnonzero(
            (self.ends < boundary)
            & (self.starts >= earliest)
            & quiet
            & (self.rows["exposure_us"] == reference_us)
        )
        after_boundary = indices[self.ends[indices] >= boundary]
        if not len(after_boundary):
            return indices, np.empty(0, dtype=int)
        anchor = after_boundary[0]
        breaks = np.flatnonzero(
            self.coverage["gap_before"][: anchor + 1]
            | self.coverage["wall_step"][: anchor + 1]
        )
        lower = int(breaks[-1]) if len(breaks) else 0
        return indices, controls[(controls >= lower) & (controls < anchor)]

    def write_window(self, dest, start, end, margin, padding):
        indices, controls = self.select(start, end, margin, padding)
        dest.attrs.update(
            clock_correction_added_ns=self.offset_ns,
            frame_count=len(indices),
            metadata_json=self.scratch.attrs["metadata_json"],
            settings_json=json.dumps(self.settings),
            baseline_before_utc_ns=start - margin,
            background_method="median of usable local quiet frames ending before earliest allowed onset",
        )
        issues = []
        pulse_rows = indices[
            (self.starts[indices] <= end) & (self.ends[indices] >= start)
        ]
        dest.attrs["nominal_pulse_frame_count"] = len(pulse_rows)
        if not len(pulse_rows):
            issues.append("no frame overlaps the nominal pulse interval")
        if len(indices) and (
            self.starts[indices].min() > start - padding
            or self.ends[indices].max() < end + padding
        ):
            issues.append("requested context is only partly covered")
        for key in ("wavelength_nm", "valid_mask"):
            self.scratch.copy(key, dest)
        if not len(indices):
            dest.attrs["status"] = "no overlapping frames"
            dest.attrs["warnings_json"] = json.dumps(issues)
            return issues
        rows = self.coverage[indices]
        dest.create_dataset("frames", data=rows)
        dest.attrs["contains_gap_or_clock_step"] = bool(
            np.any(rows["gap_before"] | rows["wall_step"])
        )
        counts = self.scratch["counts"]
        raw = dest.create_dataset(
            "raw_counts",
            (len(indices), counts.shape[1]),
            dtype=counts.dtype,
            chunks=True,
        )
        for i in range(0, len(indices), 128):
            sel = indices[i : i + 128]
            raw[i : i + len(sel)] = counts[sel]
        dest.create_dataset("background_frame_index", data=self.rows[controls])
        control_counts = (
            counts[controls]
            if len(controls)
            else np.empty((0, counts.shape[1]), dtype=counts.dtype)
        )
        dest.create_dataset("background_raw_counts", data=control_counts)
        if dest.attrs["contains_gap_or_clock_step"]:
            issues.append("time gap, clock step or exposure change in extracted rows")
        if np.any(rows["exposure_us"] != rows[0]["exposure_us"]):
            issues.append("mixed integration times")
        if len(controls) < self.settings["min_background_frames"]:
            issues.append("insufficient comparable pre-flash background")
        dest.attrs["warnings_json"] = json.dumps(issues)
        if (
            len(controls) < self.settings["min_background_frames"]
            or dest.attrs["contains_gap_or_clock_step"]
            or np.any(rows["exposure_us"] != rows[0]["exposure_us"])
        ):
            dest.attrs["status"] = (
                "raw only: no defensible common background for this window"
            )
            return issues
        background = np.median(control_counts.astype(float), axis=0)
        dest.create_dataset("background_counts", data=background)
        excess = dest.create_dataset(
            "excess_counts", raw.shape, dtype="<f8", chunks=True
        )
        for i in range(0, len(indices), 128):
            excess[i : i + 128] = raw[i : i + 128].astype(float) - background
        dest.attrs["status"] = "signed excess = raw - pre-window median"
        return issues


def _equal(name, got, expected):
    if np.asarray(got).dtype.kind == "f":
        equal = np.array_equal(got, expected, equal_nan=True)
    elif np.asarray(got).dtype.names:
        # Detector line scores may legitimately be NaN. Compare structured
        # fields individually while keeping every timestamp an integer.
        if got.dtype != expected.dtype or got.shape != expected.shape:
            raise ValueError(f"Verification failed for {name} index format")
        for field in got.dtype.names:
            _equal(f"{name}/{field}", got[field], expected[field])
        return
    else:
        equal = np.array_equal(got, expected)
    if not equal:
        raise ValueError(f"Verification failed for {name}")


def _verify_window(group, station, start, end, margin, padding):
    ix, controls = station.select(start, end, margin, padding)
    if group.attrs["clock_correction_added_ns"] != station.offset_ns or group.attrs[
        "frame_count"
    ] != len(ix):
        raise ValueError(
            f"Verification failed for {group.name} time correction or frame count"
        )
    if (
        json.loads(group.attrs["metadata_json"])
        != json.loads(station.scratch.attrs["metadata_json"])
        or json.loads(group.attrs["settings_json"]) != station.settings
        or group.attrs["baseline_before_utc_ns"] != start - margin
    ):
        raise ValueError(
            f"Verification failed for {group.name} metadata/settings or quiet-control boundary"
        )
    for key in ("wavelength_nm", "valid_mask"):
        _equal(group.name + "/" + key, group[key][:], station.scratch[key][:])
    if not len(ix):
        if "raw_counts" in group or group.attrs["status"] != "no overlapping frames":
            raise ValueError(f"Unexpected data in empty window {group.name}")
        return
    _equal(group.name + "/frames", group["frames"][:], station.coverage[ix])
    source = station.scratch["counts"]
    raw = group["raw_counts"]
    if raw.dtype != source.dtype or raw.shape != (len(ix), source.shape[1]):
        raise ValueError(f"Verification failed for {raw.name} native shape or dtype")
    _equal(
        "background frame index",
        group["background_frame_index"][:],
        station.rows[controls],
    )
    bg_raw = (
        source[controls]
        if len(controls)
        else np.empty((0, source.shape[1]), dtype=source.dtype)
    )
    _equal("background source spectra", group["background_raw_counts"][:], bg_raw)
    quality = station.coverage[ix]
    comparable = (
        len(controls) >= station.settings["min_background_frames"]
        and np.all(quality["exposure_us"] == quality["exposure_us"][0])
        and not np.any(quality["gap_before"] | quality["wall_step"])
    )
    if comparable != ("background_counts" in group) or comparable != (
        "excess_counts" in group
    ):
        raise ValueError(
            f"Verification failed for {group.name} background availability"
        )
    if comparable:
        bg = np.median(bg_raw.astype(float), axis=0)
        _equal("background per-pixel median", group["background_counts"][:], bg)
        if group["excess_counts"].shape != raw.shape:
            raise ValueError(f"Verification failed for {group.name} excess shape")
    for i in range(0, len(ix), 128):
        source_counts = source[ix[i : i + 128]]
        _equal(raw.name, raw[i : i + 128], source_counts)
        if comparable:
            _equal(
                group.name + "/excess_counts",
                group["excess_counts"][i : i + 128],
                source_counts.astype(float) - bg,
            )


def _verify_file(path, stations, groups, margin, padding, *, require_complete):
    with h5py.File(path, "r") as paired:
        if require_complete and not paired.attrs["complete"]:
            raise ValueError("Incomplete paired file")
        if len(paired) != len(groups):
            raise ValueError(
                "Paired file and source pulse catalog differ in number of windows"
            )
        for i, (start, end, pulses) in enumerate(groups, 1):
            group = paired[f"window_{i:06d}"]
            if (group.attrs["start_utc_ns"], group.attrs["end_utc_ns"]) != (
                start,
                end,
            ) or json.loads(group.attrs["local_pulses_json"]) != [
                vars(p) for p in pulses
            ]:
                raise ValueError(
                    f"Verification failed for {group.name} pulse membership or corrected time"
                )
            for label, station in zip(("A", "B"), stations):
                _verify_window(group[label], station, start, end, margin, padding)


def _input_catalog(runs, offsets, margin):
    pulses = [
        p
        for label, run, offset in zip(("A", "B"), runs, offsets)
        for p in read_pulses(run, label, offset)
    ]
    return clusters(pulses, margin)


def verify_pair(run_a, run_b, output):
    """Check an already closed paired product independently against both original runs."""
    with h5py.File(output, "r") as paired:
        if paired.attrs.get("schema") != "lightningkeeper.paired.v1":
            raise ValueError("Unsupported paired archive schema")
        offsets = tuple(map(int, paired.attrs["clock_corrections_ns"]))
        margin = round(float(paired.attrs["tolerance_s"]) * 1e9)
        padding = margin + round(float(paired.attrs["context_s"]) * 1e9)
    runs = Path(run_a), Path(run_b)
    with ExitStack() as stack:
        stations = [Station(stack, run, offset) for run, offset in zip(runs, offsets)]
        groups = _input_catalog(runs, offsets, margin)
        _verify_file(output, stations, groups, margin, padding, require_complete=True)
    return len(groups)


def extract(
    run_a, run_b, output, tolerance_s=1.0, offsets_ms=(0.0, 0.0), context_s=1.0
):
    runs = (Path(run_a), Path(run_b))
    if runs[0].resolve() == runs[1].resolve():
        raise ValueError("Select two different station directories")
    if (
        len(offsets_ms) != 2
        or not np.isfinite([tolerance_s, context_s, *offsets_ms]).all()
        or min(tolerance_s, context_s) < 0
    ):
        raise ValueError("Enter finite clock offsets and nonnegative window durations")
    offsets = [round(v * 1e6) for v in offsets_ms]
    margin = round(tolerance_s * 1e9)
    padding = margin + round(context_s * 1e9)
    groups = _input_catalog(runs, offsets, margin)
    notices = []
    with ExitStack() as stack:
        stations = [Station(stack, run, offset) for run, offset in zip(runs, offsets)]
        with h5py.File(output, "x") as out:
            out.attrs.update(
                schema="lightningkeeper.paired.v1",
                complete=False,
                source_verified=False,
                tolerance_s=tolerance_s,
                context_s=context_s,
                clock_corrections_ns=offsets,
                time_basis="corrected host read returns; exposure edges are approximate",
                station_A=runs[0].name,
                station_B=runs[1].name,
            )
            for i, (start, end, members) in enumerate(groups, 1):
                group = out.create_group(f"window_{i:06d}")
                group.attrs.update(
                    start_utc_ns=start,
                    end_utc_ns=end,
                    local_pulses_json=json.dumps([vars(p) for p in members]),
                )
                for label, station in zip(("A", "B"), stations):
                    issues = station.write_window(
                        group.create_group(label), start, end, margin, padding
                    )
                    if issues:
                        notices.append(f"{group.name}/{label}: {', '.join(issues)}")
            out.attrs["station_windows_with_warnings"] = len(notices)
        # Read the closed file back against both original sources before publishing
        # its completion flag. A failed check leaves complete=False.
        _verify_file(output, stations, groups, margin, padding, require_complete=False)
        with h5py.File(output, "r+") as completed:
            completed.attrs.modify("source_verified", True)
            completed.attrs.modify("complete", True)
    if notices:
        warnings.warn(
            f"{len(notices)} station windows have coverage/background warnings. "
            + ". ".join(notices[:3])
            + ". See warnings_json on each station window.",
            stacklevel=2,
        )
    return len(groups)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run_a", type=Path)
    p.add_argument("run_b", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--tolerance-s", type=float, default=1.0)
    p.add_argument("--context-s", type=float, default=1.0)
    p.add_argument(
        "--add-clock-offset-ms",
        type=float,
        nargs=2,
        default=(0.0, 0.0),
        metavar=("A", "B"),
    )
    p.add_argument(
        "--verify-only",
        action="store_true",
        help="Recheck an existing output against the two source runs",
    )
    a = p.parse_args(argv)
    if a.verify_only:
        print(
            f"{verify_pair(a.run_a, a.run_b, a.output)} paired windows verified against both source runs"
        )
    else:
        n = extract(
            a.run_a,
            a.run_b,
            a.output,
            a.tolerance_s,
            a.add_clock_offset_ms,
            a.context_s,
        )
        print(f"{n} paired windows saved and verified against both source runs")


if __name__ == "__main__":
    main()
