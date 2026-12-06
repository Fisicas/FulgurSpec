"""Match local optical pulse intervals to quality-screened NOAA GLM L2 LCFA granules."""

import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path

import h5py
import numpy as np

from .pair import read_pulses


def text_attr(value):
    return value.decode() if isinstance(value, bytes) else str(value)


def unix_ns(stamp):
    time = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    if time.tzinfo is None:
        # CF time coordinates without an offset use UTC.
        time = time.replace(tzinfo=timezone.utc)
    return round(time.timestamp() * 1e9)


def unpack(ds):
    source = ds[:]
    valid = np.ones(source.shape, bool)
    if "_FillValue" in ds.attrs:
        valid &= source != ds.attrs["_FillValue"]
    if (
        text_attr(ds.attrs.get("_Unsigned", "")).lower() == "true"
        and source.dtype.kind == "i"
    ):
        source = source.view(np.dtype(source.dtype.str.replace("i", "u")))
    # NOAA's netCDF4 writer stores these scalar CF attributes as one-element
    # HDF5 arrays. item() accepts both scalar and single-element encodings.
    scale = float(np.asarray(ds.attrs.get("scale_factor", 1)).item())
    offset = float(np.asarray(ds.attrs.get("add_offset", 0)).item())
    values = source.astype(float) * scale + offset
    return np.where(valid, values, np.nan)


def times(ds):
    units, origin = text_attr(ds.attrs["units"]).split(" since ")
    scale = {"seconds": 1e9, "milliseconds": 1e6, "microseconds": 1e3}[
        units.strip().lower()
    ]
    offsets = unpack(ds)
    valid = np.isfinite(offsets)
    result = np.zeros(len(offsets), dtype=np.int64)
    result[valid] = unix_ns(origin) + np.rint(offsets[valid] * scale).astype(np.int64)
    return result, valid


def distances(lat, lon, site_lat, site_lon):
    phi, base = np.radians(lat), np.radians(site_lat)
    h = (
        np.sin((phi - base) / 2) ** 2
        + np.cos(phi) * np.cos(base) * np.sin(np.radians(lon - site_lon) / 2) ** 2
    )
    return 12742 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


FIELDS = [
    "event",
    "pulse",
    "ground_start_utc_ns",
    "ground_end_utc_ns",
    "status",
    "level",
    "granule",
    "id",
    "parent_flash_id",
    "first_utc_ns",
    "last_utc_ns",
    "centroid_km",
    "radius_km",
    "tolerance_s",
    "add_ground_clock_offset_ms",
]


def match(
    run,
    paths,
    output,
    lat,
    lon,
    radius_km=30.0,
    tolerance_s=1.0,
    offset_ms=0.0,
    level="group",
):
    if (
        not np.isfinite([lat, lon, radius_km, tolerance_s, offset_ms]).all()
        or abs(lat) > 90
        or abs(lon) > 180
    ):
        raise ValueError("Invalid site or nonfinite match settings")
    if radius_km <= 0 or tolerance_s < 0 or level not in ("group", "flash"):
        raise ValueError("Invalid radius, tolerance or GLM level")
    files = set()
    for path in map(Path, paths):
        files.update(path.glob("*.nc")) if path.is_dir() else files.add(path)
    if not files:
        raise ValueError("Supply NOAA GLM-L2-LCFA .nc files or their directory")
    pulses = read_pulses(run, "optical", round(offset_ms * 1e6))
    hits = [[] for _ in pulses]
    coverage = []
    margin = round(tolerance_s * 1e9)
    for path in sorted(files):
        with h5py.File(path, "r") as f:
            coverage.append(
                tuple(
                    unix_ns(text_attr(f.attrs[k]))
                    for k in ("time_coverage_start", "time_coverage_end")
                )
            )
            ds = f"{level}_time_offset"
            if level == "group":
                first, good = times(f[ds])
                last = first
            else:
                first, good = times(f[ds + "_of_first_event"])
                last, last_good = times(f[ds + "_of_last_event"])
                good &= last_good
            ids = unpack(f[level + "_id"])
            parents = (
                unpack(f["group_parent_flash_id"])
                if level == "group"
                else np.full(len(ids), np.nan)
            )
            distance = distances(
                unpack(f[level + "_lat"]), unpack(f[level + "_lon"]), lat, lon
            )
            good &= (
                (unpack(f[level + "_quality_flag"]) == 0)
                & (distance <= radius_km)
                & np.isfinite(ids)
            )
            for j, p in enumerate(pulses):
                selected = np.flatnonzero(
                    good & (first <= p.end + margin) & (last >= p.start - margin)
                )
                for ix in selected:
                    hits[j].append(
                        dict(
                            status="candidate",
                            granule=path.name,
                            id=int(ids[ix]),
                            parent_flash_id=int(parents[ix])
                            if np.isfinite(parents[ix])
                            else "",
                            first_utc_ns=int(first[ix]),
                            last_utc_ns=int(last[ix]),
                            centroid_km=float(distance[ix]),
                        )
                    )
    # Gaps between supplied granules must not be reported as negative evidence.
    merged = []
    for a, b in sorted(coverage):
        if merged and a <= merged[-1][1] + 5_000_000:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    with Path(output).open("x", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, FIELDS)
        writer.writeheader()
        for p, match_list in zip(pulses, hits):
            covered = any(
                a <= p.start - margin and b >= p.end + margin for a, b in merged
            )
            fallback = (
                "no match within supplied coverage"
                if covered
                else "incomplete supplied time coverage"
            )
            base = dict(
                event=p.event,
                pulse=p.number,
                ground_start_utc_ns=p.start,
                ground_end_utc_ns=p.end,
                level=level,
                radius_km=radius_km,
                tolerance_s=tolerance_s,
                add_ground_clock_offset_ms=offset_ms,
            )
            for hit in match_list or [dict(status=fallback)]:
                writer.writerow({**base, **hit})
    return sum(len(v) for v in hits)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("granules", type=Path, nargs="+")
    p.add_argument("--latitude", type=float, required=True)
    p.add_argument("--longitude", type=float, required=True)
    p.add_argument("--radius-km", type=float, default=30.0)
    p.add_argument("--tolerance-s", type=float, default=1.0)
    p.add_argument("--add-clock-offset-ms", type=float, default=0.0)
    p.add_argument("--level", choices=["group", "flash"], default="group")
    a = p.parse_args(argv)
    count = match(
        a.run,
        a.granules,
        a.output,
        a.latitude,
        a.longitude,
        a.radius_km,
        a.tolerance_s,
        a.add_clock_offset_ms,
        a.level,
    )
    print(f"{count} candidate associations")


if __name__ == "__main__":
    main()
