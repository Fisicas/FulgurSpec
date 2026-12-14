"""Create a verified two-station archive from two closed run segments."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import h5py
import numpy as np

from .detector import BANDS_NM, Detector, Settings
from .pair import extract


def _summarize(run, dest):
    with (
        h5py.File(run / "scratch.h5", "r") as src,
        h5py.File(run / "session.h5", "r") as session,
    ):
        meta = json.loads(src.attrs["metadata_json"])
        detector = Detector(
            src["wavelength_nm"][:],
            src["valid_mask"][:],
            Settings(**json.loads(session.attrs["settings_json"])),
            meta["saturation_counts"],
        )
        n = len(src["frames"])
        dest.attrs.update(
            run=run.name,
            line_centers_nm=detector.lines,
            line_components_nm_json=json.dumps(detector.components),
            bands_nm=BANDS_NM,
            units="driver counts per scan",
            row_index="same row as retained session.h5 frames",
        )
        data = dest.create_dataset(
            "features",
            (n, len(detector.lines) + len(BANDS_NM)),
            dtype="f4",
            chunks=True,
            compression="gzip",
            compression_opts=1,
            shuffle=True,
        )
        for i in range(0, n, 1024):
            block = src["counts"][i : i + 1024].astype(float)
            features = [
                np.sum(block[:, t[0]] * t[3][0], axis=1)
                if t is not None
                else np.full(len(block), np.nan)
                for t in detector.templates
            ]
            features.extend(
                np.median(block[:, ix], axis=1)
                if len(ix)
                else np.full(len(block), np.nan)
                for ix in detector.band_pixels
            )
            data[i : i + len(block)] = np.column_stack(features)


def create_archive(
    run_a,
    run_b,
    output,
    *,
    offsets_ms=(0.0, 0.0),
    tolerance_s=1.0,
    context_s=1.0,
    features=True,
):
    runs = [Path(p).resolve() for p in (run_a, run_b)]
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    if any(output.is_relative_to(run) for run in runs):
        raise ValueError("Choose an archive destination outside both recording folders")
    for run in runs:
        if not (run / "scratch.h5").is_file():
            raise ValueError(
                f"Full-frame scratch is required for paired recovery: {run}"
            )
    with TemporaryDirectory(dir=output.parent, prefix=".fulgurspec-") as temp:
        work = Path(temp)
        pair = work / "paired.h5"
        count = extract(*runs, pair, tolerance_s, offsets_ms, context_s)
        with h5py.File(pair, "r") as f:
            warnings = int(f.attrs["station_windows_with_warnings"])
        files = {"paired.h5": pair}
        for label, run in zip("AB", runs):
            for path in [
                *run.glob("*.json"),
                *run.glob("*.jsonl"),
                *run.glob("*.npy"),
                *run.glob("*.npz"),
                run / "session.h5",
                *(run / "events").glob("event_*.h5"),
            ]:
                files[f"{label}/{path.relative_to(run).as_posix()}"] = path
        if features:
            summary = work / "whole_night_features.h5"
            with h5py.File(summary, "x") as f:
                for label, run in zip("AB", runs):
                    _summarize(run, f.create_group(label))
            files[summary.name] = summary
        archive = work / "archive.zip"
        hashes = {}
        with ZipFile(archive, "x", ZIP_DEFLATED, compresslevel=4) as z:
            for name, path in files.items():
                z.write(path, name)
                with path.open("rb") as src:
                    hashes[name] = hashlib.file_digest(src, "sha256").hexdigest()
            manifest = dict(
                schema="fulgurspec.compact.v1",
                runs=[r.name for r in runs],
                windows=count,
                station_windows_with_warnings=warnings,
                clock_correction_added_ms=list(offsets_ms),
                sha256=hashes,
            )
            z.writestr("manifest.json", json.dumps(manifest, indent=2))
        with ZipFile(archive) as z:
            if json.loads(z.read("manifest.json")) != manifest:
                raise ValueError("Archive manifest verification failed")
            for name, expected in hashes.items():
                with z.open(name) as item:
                    if hashlib.file_digest(item, "sha256").hexdigest() != expected:
                        raise ValueError(f"Archive verification failed: {name}")
        # Publish only a fully verified archive; concurrent exports cannot replace a prior file.
        if os.name == "nt":
            archive.rename(output)
        else:
            os.link(archive, output)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("run_a", "run_b", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--add-clock-offset-ms", type=float, nargs=2, default=(0, 0))
    parser.add_argument("--tolerance-s", type=float, default=1.0)
    parser.add_argument("--context-s", type=float, default=1.0)
    parser.add_argument(
        "--windows-only", action="store_true", help="Omit whole-night feature summaries"
    )
    args = parser.parse_args()
    result = create_archive(
        args.run_a,
        args.run_b,
        args.output,
        offsets_ms=args.add_clock_offset_ms,
        tolerance_s=args.tolerance_s,
        context_s=args.context_s,
        features=not args.windows_only,
    )
    print(
        f"Verified {result['windows']} paired windows; {result['station_windows_with_warnings']} station-window warnings."
    )
