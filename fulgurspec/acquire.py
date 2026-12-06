"""One continuous recording process for a hardware, simulated, or replay station."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import platform
from queue import Full, Queue
import socket
import sys
from threading import Thread
import time

import numpy as np

from . import DISPLAY_NAME, __version__
from .detector import Frame, Settings
from .hardware import open_device
from .hardware_profile import station_profile
from .station_clock import ClockLog, utc_now_ns
from .storage import Recorder


def _read_json(path):
    if path is None:
        return {}
    data = Path(path).read_text(encoding="utf-8-sig")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _write_json(path, record):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(record, allow_nan=False, ensure_ascii=False), encoding="utf-8"
    )
    # Windows anti-virus or a GUI read can hold the old file for a few ms.
    for attempt in range(5):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.005 * 2**attempt)


def _replay_source(path, expected_serial):
    with np.load(path, allow_pickle=False) as source:
        axis = source["wavelength_nm"].copy()
        spectra = source["counts"]
        utc = source["utc_ns"]
        mono = source["mono_ns"] if "mono_ns" in source else utc - utc[0]
        exposure = np.broadcast_to(source["exposure_us"], (len(utc),))
        serial = str(source["serial"].item()) if "serial" in source else path.stem
        if expected_serial and expected_serial != serial:
            raise ValueError(f"Replay serial is {serial}, requested {expected_serial}")
        if (
            spectra.shape != (len(utc), len(axis))
            or not len(utc)
            or utc.ndim != 1
            or mono.shape != utc.shape
            or (np.diff(mono) <= 0).any()
            or (exposure <= 0).any()
            or not np.isfinite(spectra).all()
        ):
            raise ValueError("Replay spectra, times, or exposures are unusable")
        valid = (
            source["valid_mask"]
            if "valid_mask" in source
            else np.ones(len(axis), dtype=bool)
        )
        ceiling = (
            float(source["saturation_counts"].item())
            if "saturation_counts" in source
            else None
        )
        if ceiling is None:
            raise ValueError("Provide instrument saturation_counts in the replay NPZ")
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        meta = dict(
            backend="replay",
            serial=serial,
            integration_us=int(exposure[0]),
            saturation_counts=ceiling,
            replay_file=path.name,
            replay_sha256=digest,
            mono_source="captured"
            if "mono_ns" in source
            else "derived from archived UTC differences",
            wavelength_source="wavelength_nm from replay input",
        )
        frames = (
            Frame(i, int(t), int(mono[i]), int(exposure[i]), spectra[i])
            for i, t in enumerate(utc)
        )
        return axis, meta, valid, frames


def _live_frames(device, reconnect, out, state, stop_path):
    seq = 0
    retries = 0
    while True:
        start = time.perf_counter_ns()
        try:
            values = device.read()
        except Exception as exc:
            state["transport_errors"] += 1
            # A failed read may already have integrated a scan. Reserve its
            # sequence position so the detector and index see a discontinuity.
            seq += 1
            if reconnect is None:
                raise
            while retries < 3:
                retries += 1
                with (out / "transport.jsonl").open("a", encoding="utf-8") as log:
                    log.write(
                        json.dumps(
                            dict(
                                utc_ns=utc_now_ns(),
                                next_seq=seq,
                                retry=retries,
                                error=str(exc),
                            )
                        )
                        + "\n"
                    )
                state["message"] = (
                    f"Reopening the same instrument (attempt {retries}/3)"
                )
                if stop_path.exists():
                    return
                time.sleep(retries * 0.5)
                try:
                    device = reconnect()
                    state["reconnections"] += 1
                    state["message"] = "Reconnected; rebuilding background"
                    break
                except Exception as recovery_error:
                    exc = recovery_error
            else:
                raise RuntimeError(
                    f"Station could not recover after three retries: {exc}"
                ) from exc
            continue
        mono = time.perf_counter_ns()
        utc = utc_now_ns()
        yield Frame(seq, utc, mono, device.metadata["integration_us"], values, start)
        seq += 1
        retries = 0


def _process_frames(
    out,
    frames,
    recorder,
    spool,
    state,
    axis,
    valid,
    stop_path,
    duration,
    replay,
    queue_frames,
):
    # All HDF5 writes and trigger processing run on a single consumer thread.
    # A slow plot or disk write cannot block the acquisition until the queue fills.
    inbox = Queue(maxsize=queue_frames)
    errors = []
    preview_stride = max(1, math.ceil(len(axis) / 512))
    channels = np.arange(len(axis))[::preview_stride]
    state["wavelength_nm"] = axis[channels].tolist()

    def consume():
        last_update = 0.0
        frame = result = None

        def update_preview():
            preview = frame.counts[channels]
            values = [float(v) if np.isfinite(v) else None for v in preview]
            state.update(
                utc_ns=int(frame.utc_ns),
                counts=values,
                peak_counts=float(np.max(frame.counts[valid])),
                score=float(result.score),
                trigger_state=result.state,
                reason=result.reason,
                saturated=bool(result.saturated),
            )

        try:
            while True:
                item = inbox.get()
                if item is None:
                    if frame is not None:
                        update_preview()
                    break
                frame = item
                if spool is not None:
                    spool.push(frame)
                result = recorder.push(frame)
                state["frames"] += 1
                state["events"] = max(state["events"], result.event_id or 0)
                now = time.monotonic()
                if now - last_update >= 0.5:
                    last_update = now
                    update_preview()
                    try:
                        _write_json(out / "status.json", dict(state))
                    except PermissionError:
                        # An external viewer may temporarily lock this optional
                        # preview. Keep storing spectra and retry next update.
                        state["preview_write_conflicts"] += 1
        except BaseException as exc:
            errors.append(exc)

    worker = Thread(target=consume, name="spectral-event-writer")
    started = time.monotonic()
    last_stop_poll = started - 1.0
    prev = first = None
    worker.start()
    reason = "replay complete" if replay else "stopped"
    try:
        for frame in frames:
            if errors:
                raise errors[0]
            state["reads"] += 1
            if first is None:
                first = frame
            if prev is not None:
                interval = frame.mono_ns - prev.mono_ns
                state["max_return_interval_ms"] = max(
                    state["max_return_interval_ms"], interval / 1e6
                )
                if interval > max(3 * frame.exposure_us * 1000, 250_000_000):
                    state["long_read_intervals"] += 1
                if abs((frame.utc_ns - prev.utc_ns) - interval) > 20_000_000:
                    state["wall_clock_steps_over_20ms"] += 1
                if frame.mono_ns > first.mono_ns:
                    state["cadence_hz"] = (
                        (state["reads"] - 1) * 1e9 / (frame.mono_ns - first.mono_ns)
                    )
            prev = frame
            if replay:
                # Offline replay can wait for analysis, losslessly.
                while not errors:
                    try:
                        inbox.put(frame, timeout=0.1)
                        break
                    except Full:
                        continue
            else:
                try:
                    inbox.put_nowait(frame)
                except Full:
                    state["dropped"] += 1
            state["max_queue_depth"] = max(state["max_queue_depth"], inbox.qsize())
            now = time.monotonic()
            if now - last_stop_poll >= 0.2:
                last_stop_poll = now
                if stop_path.exists():
                    reason = "stop requested"
                    break
            if duration is not None and now - started >= duration:
                reason = "duration reached"
                break
    except KeyboardInterrupt:
        reason = "keyboard interrupt"
    finally:
        while worker.is_alive():
            try:
                inbox.put(None, timeout=0.1)
                break
            except Full:
                continue
        worker.join()
    if errors:
        raise errors[0]
    if state["frames"] + state["dropped"] != state["reads"]:
        raise RuntimeError("Frame accounting mismatch")
    return reason


def record(args):
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=False)
    state = dict(
        state="starting",
        message="Opening station",
        backend=args.backend,
        serial=args.serial,
        integration_us=None,
        frames=0,
        events=0,
        dropped=0,
        reads=0,
        utc_ns=None,
        cadence_hz=0.0,
        counts=[],
        wavelength_nm=[],
        max_queue_depth=0,
        max_return_interval_ms=0.0,
        long_read_intervals=0,
        wall_clock_steps_over_20ms=0,
        transport_errors=0,
        reconnections=0,
        preview_write_conflicts=0,
    )
    try:
        with ExitStack() as stack:
            user_meta = _read_json(args.metadata)
            settings = Settings(**_read_json(args.settings))
            replay = args.backend == "replay"
            stop_path = args.stop_file or output / "stop.request"
            if replay:
                axis, hardware, valid, frames = _replay_source(
                    args.replay_file, args.serial
                )
            else:
                serial = args.serial if args.serial else "SIM-STATION"
                devices = stack.enter_context(ExitStack())
                integration = round(args.integration_ms * 1000)
                device = devices.enter_context(
                    open_device(args.backend, serial, integration)
                )
                factory_axis, hardware = device.wavelength_nm, device.metadata
                axis, valid, profile = station_profile(
                    args.backend,
                    factory_axis,
                    args.profile_example,
                    not args.no_example_profile,
                )

                def reopen():
                    devices.close()
                    new = devices.enter_context(
                        open_device(args.backend, serial, integration)
                    )
                    if (
                        not np.array_equal(factory_axis, new.wavelength_nm)
                        or hardware != new.metadata
                    ):
                        raise RuntimeError(
                            "Device settings or wavelength axis changed across reconnection"
                        )
                    return new

                frames = _live_frames(
                    device,
                    reopen if args.backend != "sim" else None,
                    output,
                    state,
                    stop_path,
                )
            if args.pixel_mask is not None:
                mask = np.load(args.pixel_mask, allow_pickle=False)
                if mask.shape != valid.shape or mask.dtype != np.bool_:
                    raise ValueError(
                        "Pixel mask must be a native-axis boolean .npy array (True = usable)"
                    )
                valid = valid & mask
            state.update(
                serial=hardware["serial"], integration_us=hardware["integration_us"]
            )
            metadata = dict(user_meta)
            metadata.update(
                hardware,
                station_notes=user_meta,
                recorder_software=DISPLAY_NAME,
                recorder_version=__version__,
                recorder_host=socket.gethostname(),
                platform=platform.platform(),
                station_clock="UTC wall time and monotonic read return",
                monotonic_clock=time.get_clock_info("perf_counter").implementation,
                monotonic_resolution_s=time.get_clock_info("perf_counter").resolution,
                utc_clock="GetSystemTimePreciseAsFileTime"
                if os.name == "nt"
                else "time.time_ns",
                clock_offset_ms=args.clock_offset_ms,
                clock_uncertainty_ms=args.clock_uncertainty_ms,
                clock_offset_convention="UTC reference minus host; original timestamps retained",
                read_timing="Host read-return time; exposure boundaries are approximate",
                queue_frames=args.queue_frames,
                scratch_requested=args.spool,
            )
            if replay:
                metadata["station_clock"] = "archived source clock"
                metadata["utc_clock"] = "archived UTC values"
                metadata["monotonic_clock"] = hardware["mono_source"]
                metadata["monotonic_resolution_s"] = None
            else:
                metadata.update(profile)
            metadata["excluded_pixels"] = int((~valid).sum())
            recorder = stack.enter_context(
                Recorder(output, axis, metadata, settings, valid_mask=valid)
            )
            if not replay:
                with (output / "wavelength_nm_device.npy").open("xb") as original:
                    np.save(original, factory_axis, allow_pickle=False)
            spool = None
            if args.spool:
                from .spool import NightSpool

                spool = stack.enter_context(
                    NightSpool(output, axis, metadata, valid_mask=valid)
                )
            if not replay:
                stack.enter_context(ClockLog(output, args.ntp_server))
            state.update(state="recording", message="Recording")
            _write_json(output / "status.json", state)
            reason = _process_frames(
                output,
                frames,
                recorder,
                spool,
                state,
                axis,
                valid,
                stop_path,
                args.duration_s,
                replay,
                args.queue_frames,
            )
        state.update(state="stopped", message=reason)
        return 0
    except Exception as exc:
        state.update(state="error", message=f"{type(exc).__name__}: {exc}")
        print(state["message"], file=sys.stderr, flush=True)
        return 1
    finally:
        _write_json(output / "status.json", state)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend", choices=["maya", "usb650", "sim", "replay"], required=True
    )
    parser.add_argument(
        "--serial", help="Expected hardware serial; required for physical acquisition"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="A new station run directory"
    )
    parser.add_argument("--integration-ms", type=float, default=50.0)
    parser.add_argument(
        "--duration-s", type=float, help="Stop after this wall-clock duration"
    )
    parser.add_argument(
        "--stop-file", type=Path, help="Stop and flush when this sentinel exists"
    )
    parser.add_argument(
        "--spool",
        action="store_true",
        help="Write temporary full-frame scratch for pairing",
    )
    parser.add_argument(
        "--metadata", type=Path, help="Station/optics/session notes as a JSON object"
    )
    parser.add_argument(
        "--settings", type=Path, help="Overrides for detector.Settings as a JSON object"
    )
    parser.add_argument(
        "--pixel-mask",
        type=Path,
        help="Boolean .npy array, True for usable native pixels",
    )
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument(
        "--profile-example",
        type=Path,
        help="Explicit path to the matching archived instrument profile NPZ",
    )
    profiles.add_argument(
        "--no-example-profile",
        action="store_true",
        help="Use the native factory axis without an archived mask",
    )
    parser.add_argument(
        "--replay-file", "--replay", type=Path, help="Offline replay .npz"
    )
    parser.add_argument("--queue-frames", type=int, default=256)
    parser.add_argument(
        "--clock-offset-ms",
        type=float,
        help="Measured external UTC reference minus host in ms",
    )
    parser.add_argument(
        "--clock-uncertainty-ms",
        type=float,
        help="Estimated uncertainty of that offset in ms",
    )
    parser.add_argument(
        "--ntp-server",
        help="Log SNTP server-minus-host offsets and round trips each minute",
    )
    args = parser.parse_args(argv)
    if args.backend in {"maya", "usb650"} and not args.serial:
        parser.error("A physical instrument requires --serial")
    if (args.backend == "replay") != bool(args.replay_file):
        parser.error("Supply --replay-file together with --backend replay")
    if args.profile_example and args.backend not in {"maya", "usb650"}:
        parser.error("Example profiles require a physical instrument backend")
    if (
        not math.isfinite(args.integration_ms)
        or args.integration_ms <= 0
        or (
            args.duration_s is not None
            and (not math.isfinite(args.duration_s) or args.duration_s <= 0)
        )
        or not 1 <= args.queue_frames <= 4096
    ):
        parser.error(
            "Expected positive finite exposure/duration and 1–4096 queue frames"
        )
    if (
        args.clock_offset_ms is not None
        and not math.isfinite(args.clock_offset_ms)
        or args.clock_uncertainty_ms is not None
        and (
            not math.isfinite(args.clock_uncertainty_ms)
            or args.clock_uncertainty_ms < 0
        )
    ):
        parser.error(
            "Expected a finite clock offset and nonnegative finite uncertainty"
        )
    try:
        return record(args)
    except FileExistsError:
        parser.error("Choose a new run directory; an output path already exists")


if __name__ == "__main__":
    raise SystemExit(main())
