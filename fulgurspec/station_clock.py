"""Optional SNTP evidence for cross-station comparison. Never sets the PC clock."""

from __future__ import annotations

import json
import os
import socket
import struct
import time
from threading import Event, Thread


NTP_EPOCH = 2_208_988_800

# On Windows, Python 3.12's time.monotonic_ns() and time.time_ns() can
# have coarse ticks even though their return values are expressed in ns.
if os.name == "nt":
    import ctypes

    _filetime = ctypes.WinDLL("kernel32").GetSystemTimePreciseAsFileTime
    _filetime.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
    _filetime.restype = None

    def utc_now_ns():
        value = ctypes.c_uint64()
        _filetime(ctypes.byref(value))
        return (value.value - 116_444_736_000_000_000) * 100
else:
    utc_now_ns = time.time_ns


def _ntp_stamp(ns):
    seconds, remainder = divmod(ns, 10**9)
    return struct.pack("!II", (seconds + NTP_EPOCH) % 2**32, remainder * 2**32 // 10**9)


def _unix_seconds(data, reference):
    seconds, fraction = struct.unpack("!II", data)
    # Select the NTP era nearest the reference including after the 2036 rollover.
    seconds += 2**32 * round((reference + NTP_EPOCH - seconds) / 2**32)
    return seconds - NTP_EPOCH + fraction / 2**32


def sntp(server):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(2)
        client.connect((server, 123))
        request = bytearray(48)
        request[0] = 0x23
        t1 = utc_now_ns()
        start_mono = time.perf_counter_ns()
        request[40:48] = _ntp_stamp(t1)
        client.send(request)
        data = client.recv(512)
        t4 = utc_now_ns()
        end_mono = time.perf_counter_ns()
        if (
            len(data) < 48
            or data[0] & 7 != 4
            or data[0] >> 6 == 3
            or not 1 <= data[1] <= 15
            or data[24:32] != request[40:48]
            or not int.from_bytes(data[32:40], "big")
            or not int.from_bytes(data[40:48], "big")
        ):
            raise ValueError("Unusable SNTP reply")
        if abs((t4 - t1) - (end_mono - start_mono)) > 20_000_000:
            raise ValueError("Host clock stepped during SNTP exchange")
        t2 = _unix_seconds(data[32:40], t4 / 1e9)
        t3 = _unix_seconds(data[40:48], t4 / 1e9)
        return dict(
            utc_ns=t4,
            mono_ns=end_mono,
            server=server,
            ip=client.getpeername()[0],
            stratum=data[1],
            server_minus_host_s=((t2 - t1 / 1e9) + (t3 - t4 / 1e9)) / 2,
            network_round_trip_s=(end_mono - start_mono) / 1e9 - (t3 - t2),
        )


class ClockLog:
    def __init__(self, directory, server):
        self.file = (directory / "clock_checks.jsonl").open("x", encoding="utf-8")
        self.stop = Event()
        self.thread = Thread(target=self._run, args=(server,), daemon=True)

    def _run(self, server):
        # Own the file in this thread so DNS stalls cannot race recorder shutdown.
        with self.file as log:
            while not self.stop.is_set():
                row = dict(
                    utc_ns=utc_now_ns(), mono_ns=time.perf_counter_ns(), source="host"
                )
                if server:
                    try:
                        row.update(sntp(server), source="SNTP")
                    except (OSError, ValueError) as exc:
                        row.update(server=server, error=str(exc))
                log.write(json.dumps(row) + "\n")
                log.flush()
                self.stop.wait(60)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join(timeout=3)
