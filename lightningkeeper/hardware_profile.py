"""Recover the December 4 calibration and pixel mask only for the matching detector axis."""

import hashlib
from pathlib import Path

import numpy as np


PROFILES = {
    "maya": (
        "maya_event50.npz",
        "532d8c86673585a199a2be067946b2224b17024be275d7950ec9621b19d234c1",
        "d3a9d602228b9a90884f41bdd8117643f3f23ffb2bc389e6288b7b0bc2e75585",
        "06ce57b2211b2e6a71ffacceb09ce5217a4ab8dd7db500312b32ea302c5759b5",
        "31b82a6cdeec8f7373ad433b2dcb8d17b5f594849f34d270817d91d0c168a7f6",
        "November 1, 2026 Hg/Ar same-detector air calibration",
    ),
    "usb650": (
        "usb650_event50.npz",
        "225c9ec86346f2e085a8236929a07a2c84ff778705235d18e7bed8d2644b6a06",
        "22cd3cfd4327909844b7841f84d5f62716811972b379adcf01a533142b169ee5",
        "225c9ec86346f2e085a8236929a07a2c84ff778705235d18e7bed8d2644b6a06",
        "51d5b348b9ec58007c760cdd2548ee65c82e154d797fd8fba6f00ce937da3ef0",
        "USB650 EEPROM wavelength axis",
    ),
}


def axis_digest(axis):
    return hashlib.sha256(np.ascontiguousarray(axis, dtype="<f8").tobytes()).hexdigest()


def station_profile(backend, native, explicit_path=None, automatic=True):
    digest = axis_digest(native)
    meta = dict(
        factory_axis_sha256_float64_le=digest,
        factory_axis_file="wavelength_nm_device.npy",
        profile_status="native axis, no historical mask",
    )
    valid = np.ones(len(native), dtype=bool)
    if backend not in PROFILES or not automatic and explicit_path is None:
        return native, valid, meta
    filename, axis_hash, shard_hash, calibration_hash, mask_hash, calibration = (
        PROFILES[backend]
    )
    path = explicit_path or Path(__file__).resolve().parents[1] / "examples" / filename
    if digest != axis_hash or not path.is_file():
        if explicit_path is not None:
            raise ValueError(
                "Selected example profile missing or differs from this factory-axis fingerprint"
            )
        meta["profile_status"] += (
            " (known unit profile unavailable or fingerprint differs)"
        )
        return native, valid, meta
    with np.load(path, allow_pickle=False) as src:
        # Reading only these small arrays avoids loading example spectra in live capture.
        axis = src["wavelength_nm"]
        mask = src["valid_mask"]
        if (
            not np.array_equal(src["wavelength_nm_device"], native)
            or str(src["source_sha256"].item()) != shard_hash
            or str(src["serial"].item()) != f"example-{backend}"
            or axis_digest(axis) != calibration_hash
            or hashlib.sha256(mask.tobytes()).hexdigest() != mask_hash
            or axis.shape != native.shape
            or not np.isfinite(axis).all()
            or not np.all(np.diff(axis) > 0)
            or mask.shape != native.shape
            or mask.dtype != np.bool_
            or not mask.any()
        ):
            raise ValueError(
                "Profile contents disagree with the archived detector identity or native axis"
            )
    with path.open("rb") as source:
        profile_sha = hashlib.file_digest(source, "sha256").hexdigest()
    meta.update(
        profile_status="matched exact factory axis, backend and archived source shard",
        profile_file=path.name,
        profile_file_sha256=profile_sha,
        profile_shard_sha256=shard_hash,
        wavelength_source=calibration,
        profile_excluded_pixels=int((~mask).sum()),
        analysis_axis_sha256_float64_le=axis_digest(axis),
    )
    return axis, mask, meta
