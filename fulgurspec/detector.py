"""Causal, single-instrument detection on increasing native-pixel wavelengths."""

from collections import deque
from dataclasses import dataclass
import math

import numpy as np


LINES_NM = (777.417, 844.636, 821.75, 868.25, 746.831, 656.281, 500.515, 567.956)
# The first eight columns stay identical to older lightning records.
# Each unresolved blend is one feature, never two votes for the same complex.
METALS = (
    ("MgI", (516.73, 517.27, 518.36)),
    ("NaI", (589.00, 589.59)),
    ("FeI527", (526.95,)),
    ("FeI533", (532.80,)),
    ("FeI537", (537.15,)),
    ("CaIIK", (393.37,)),
    ("CaIIH", (396.85,)),
    ("MgII", (448.11,)),
)
METEOR_SCALES = (2, 4, 8, 16)
BANDS_NM = ((420.0, 510.0), (530.0, 640.0), (660.0, 740.0))


@dataclass(frozen=True)
class Settings:
    background_s: float = 2.0
    min_background_frames: int = 12
    pre_s: float = 0.75
    post_s: float = 1.0
    line_fwhm_nm: float = 1.8
    oxygen_sigma: float = 8.0
    pair_sigma: float = 5.0
    broadband_sigma: float = 8.0
    line_noise_floor_counts: float = 1.0
    band_noise_floor_counts: float = 0.6
    pulse_valley_fraction: float = 0.5
    quiet_checkpoint_s: float = 60.0
    sustained_level_s: float = 5.0
    max_history_frames: int = 4096

    profile: str = "lightning"
    metal_sigma: float = 8.0

    @classmethod
    def preset(cls, profile="lightning", **overrides):
        defaults = (
            {"background_s": 5.0, "pre_s": 2.0, "post_s": 5.0}
            if profile == "meteor"
            else {}
        )
        return cls(profile=profile, **(defaults | overrides))

    def __post_init__(self):
        if self.profile not in ("lightning", "meteor"):
            raise ValueError("Unknown detector profile")
        for key, value in vars(self).items():
            if key == "profile":
                continue
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"Invalid detector setting {key}")
        if any(
            x <= 0
            for x in (
                self.background_s,
                self.post_s,
                self.line_fwhm_nm,
                self.line_noise_floor_counts,
                self.band_noise_floor_counts,
                self.oxygen_sigma,
                self.pair_sigma,
                self.metal_sigma,
                self.broadband_sigma,
            )
        ):
            raise ValueError(
                "Durations, score cutoffs and noise floors must be positive"
            )
        if not isinstance(self.min_background_frames, int) or not isinstance(
            self.max_history_frames, int
        ):
            raise ValueError("History limits must be integers")
        if not 3 <= self.min_background_frames <= self.max_history_frames:
            raise ValueError(
                "Require at least three quiet frames within the bounded history"
            )
        if self.sustained_level_s <= 0:
            raise ValueError("Sustained level duration must be positive")
        if not 0 < self.pulse_valley_fraction < 1:
            raise ValueError("Pulse valley fraction must lie between zero and one")


@dataclass(frozen=True)
class Frame:
    seq: int
    utc_ns: int
    mono_ns: int
    exposure_us: int
    counts: np.ndarray
    read_start_mono_ns: int | None = None


@dataclass(frozen=True)
class Result:
    triggered: bool
    event_id: int | None
    score: float
    reason: str
    state: str
    line_scores: np.ndarray
    saturated: bool


class Detector:
    def __init__(self, wavelengths_nm, valid_mask, settings, saturation_counts):
        self.wavelength = np.asarray(wavelengths_nm, dtype=float)
        self.good = np.asarray(valid_mask, dtype=bool)
        if (
            self.wavelength.ndim != 1
            or len(self.wavelength) < 3
            or self.good.shape != self.wavelength.shape
            or not self.good.any()
            or not np.isfinite(self.wavelength).all()
            or np.any(np.diff(self.wavelength) <= 0)
        ):
            raise ValueError(
                "Expected an increasing finite native axis and valid-pixel mask"
            )
        self.settings = settings
        self.saturation_counts = saturation_counts
        self.quiet = deque(maxlen=settings.max_history_frames)
        self.recent = deque(maxlen=4)
        self.templates = []
        self.meteor = settings.profile == "meteor"
        self.metals = METALS if self.meteor else ()
        self.lines = LINES_NM + tuple(sum(w) / len(w) for _, w in self.metals)
        self.components = tuple((c,) for c in LINES_NM) + tuple(
            w for _, w in self.metals
        )
        for c, wavelengths in zip(self.lines, self.components):
            ix = np.flatnonzero(self.good & (np.abs(self.wavelength - c) <= 5.0))
            x = self.wavelength[ix] - c
            core = np.abs(x) <= settings.line_fwhm_nm * 0.70
            if core.sum() < 2 or (x < -2).sum() < 2 or (x > 2).sum() < 2:
                self.templates.append(None)
                continue
            g = np.exp(-4.0 * np.log(2) * (x / settings.line_fwhm_nm) ** 2)
            if len(wavelengths) > 1:
                # Equal component weights are a detection proxy, not a line ratio.
                g = sum(
                    np.exp(
                        -4.0 * np.log(2) * ((x + c - w) / settings.line_fwhm_nm) ** 2
                    )
                    for w in wavelengths
                )
                g /= g.max()
            design = np.column_stack((g, np.ones(len(ix)), x))
            self.templates.append((ix, x, core, np.linalg.pinv(design)))
        self.band_pixels = [
            np.flatnonzero(
                self.good & (self.wavelength >= lo) & (self.wavelength <= hi)
            )
            for lo, hi in BANDS_NM
        ]
        self.usable = np.array(
            [t is not None for t in self.templates]
            + [len(ix) >= 5 for ix in self.band_pixels]
        )
        if not self.usable.any():
            raise ValueError(
                "Instrument axis covers none of the configured lightning features"
            )
        self.noise_floor = np.array(
            [settings.line_noise_floor_counts] * len(self.lines)
            + [settings.band_noise_floor_counts] * len(BANDS_NM)
        )
        self._background = None
        self._background_stamp = None
        self.last_features = self.last_sigma = self.last_center = None
        self.returned_to_background = False

    def reset(self):
        self.quiet.clear()
        self.recent.clear()
        self._background = self._background_stamp = None

    def median_spectrum(self):
        """Native, unscaled median of accepted frames, as used for an event."""
        if not self.quiet:
            return None
        stamp = (self.quiet[0][0].seq, self.quiet[-1][0].seq)
        if stamp != self._background_stamp:
            self._background = np.median(
                np.stack([item[0].counts for item in self.quiet]), axis=0
            )
            self._background_stamp = stamp
        return self._background

    def features(self, counts):
        heights = [
            float(t[3][0] @ counts[t[0]]) if t is not None else 0.0
            for t in self.templates
        ]
        band_levels = [
            float(np.median(counts[ix])) if len(ix) >= 5 else 0.0
            for ix in self.band_pixels
        ]
        return np.array(heights + band_levels)

    def _line_supported(self, index, counts, baseline):
        # A single hot pixel can mimic a large fitted height at a known wavelength.
        # Require two near-center native samples after local continuum subtraction.
        ix, x, core, inverse = self.templates[index]
        residual = counts[ix] - baseline[ix]
        height, offset, slope = inverse @ residual
        return (
            height > 0
            and np.sum((residual - offset - slope * x)[core] > 0.2 * height) >= 2
        )

    def _metal_hit(self, z, counts, baseline):
        first = len(LINES_NM)
        hits = [
            i
            for i in range(first, len(self.lines))
            if z[i] >= min(self.settings.metal_sigma, self.settings.pair_sigma)
            and self._line_supported(i, counts, baseline)
        ]
        for i in hits:
            if i < first + 2 and z[i] >= self.settings.metal_sigma:
                return self.metals[i - first][0], float(z[i])
        votes = [float(z[i]) for i in hits if z[i] >= self.settings.pair_sigma]
        return ("pair", max(votes)) if len(votes) >= 2 else ("", 0.0)

    def _integrated_hit(self, frame, features, samples):
        # Only prior quiet, contiguous scans plus this one. Keep the reference
        # disjoint from the test interval. Never extend an event with old hits.
        metals = slice(len(LINES_NM), len(self.lines))
        prior_frames = [f for f, _ in self.quiet]
        for n in METEOR_SCALES:
            if len(samples) < self.settings.min_background_frames + n - 1:
                break
            if (
                prior_frames[1 - n].seq != frame.seq - n + 1
                or frame.mono_ns - prior_frames[1 - n].mono_ns
                > self.settings.pre_s * 1e9
            ):
                break
            ref = samples[: 1 - n, metals]
            mean = (samples[1 - n :, metals].sum(axis=0) + features[metals]) / n
            center = np.median(ref, axis=0)
            sd = np.maximum(
                self.noise_floor[metals],
                1.4826 * np.median(np.abs(ref - center), axis=0),
            )
            # A lower bound for white noise, also use empirical scatter of
            # overlapping averages to penalize structured sky fluctuations.
            noise = sd / np.sqrt(n)
            if len(ref) >= n + 10:
                sums = np.vstack((np.zeros(len(self.metals)), np.cumsum(ref, axis=0)))
                means = (sums[n:] - sums[:-n]) / n
                noise = np.maximum(
                    noise,
                    1.4826
                    * np.median(np.abs(means - np.median(means, axis=0)), axis=0),
                )
            z = np.zeros(len(self.lines))
            z[metals] = (mean - center) / noise
            if np.max(z) < min(self.settings.pair_sigma, self.settings.metal_sigma):
                continue
            prior = [f.counts for f, _ in self.quiet]
            avg = np.mean(prior[1 - n :] + [frame.counts], axis=0)
            bg = np.median(prior[: 1 - n], axis=0)
            name, score = self._metal_hit(z, avg, bg)
            if name:
                # Keep all contributing frames out of the stored event baseline.
                for _ in range(n - 1):
                    self.quiet.pop()
                return f"met_{name}_{n}", score
        return "", 0.0

    def evaluate(self, frame, frozen):
        config = self.settings
        while (
            self.quiet
            and not frozen
            and frame.mono_ns - self.quiet[0][0].mono_ns > config.background_s * 1e9
        ):
            self.quiet.popleft()
        features = self.features(frame.counts)
        self.last_features = features
        self.returned_to_background = False
        saturated = bool(np.any(frame.counts[self.good] >= self.saturation_counts))
        z = np.zeros(len(features))
        reason = ""
        score = 0.0
        ready = len(self.quiet) >= config.min_background_frames
        if ready:
            samples = np.stack([item[1] for item in self.quiet])
            center = np.median(samples, axis=0)
            sigma = np.maximum(
                self.noise_floor, 1.4826 * np.median(np.abs(samples - center), axis=0)
            )
            self.last_center, self.last_sigma = center, sigma
            z = (features - center) / sigma
            z[~self.usable] = 0
            line_z = z[: len(self.lines)]
            tentative = np.flatnonzero(
                line_z
                >= min(config.oxygen_sigma, config.pair_sigma, config.metal_sigma)
            )
            supported = []
            if len(tentative):
                bg = self.median_spectrum()
                supported = [
                    i for i in tentative if self._line_supported(i, frame.counts, bg)
                ]
            oxygen = 0 in supported and line_z[0] >= config.oxygen_sigma
            pair = sum(line_z[i] >= config.pair_sigma for i in supported) >= 2
            # The rapid increment against the last four reads rejects gradual dawn
            # brightening. Two broad spectral medians suppress a single bad pixel.
            recent = np.median(np.stack(self.recent), axis=0) if self.recent else center
            bands = slice(len(self.lines), None)
            band_scores = np.minimum(z[bands], ((features - recent) / sigma)[bands])
            broad = np.partition(band_scores, -2)[-2] >= config.broadband_sigma
            metal = [i for i in supported if i >= len(LINES_NM)]
            if pair:
                reason = (
                    "met_pair_1"
                    if any(line_z[i] >= config.pair_sigma for i in metal)
                    else "multiline"
                )
            elif any(
                i < len(LINES_NM) + 2 and line_z[i] >= config.metal_sigma for i in metal
            ):
                winner = next(
                    i
                    for i in metal
                    if i < len(LINES_NM) + 2 and line_z[i] >= config.metal_sigma
                )
                reason = "met_" + self.metals[winner - len(LINES_NM)][0] + "_1"
            elif oxygen:
                reason = "oxygen777"
            elif broad:
                reason = "broadband"
            trusted_lines = [line_z[i] for i in supported]
            score = max([0.0, float(np.partition(band_scores, -2)[-2])] + trusted_lines)
            if self.meteor and not frozen and not reason and not saturated:
                reason, integrated = self._integrated_hit(frame, features, samples)
                if reason:
                    score = integrated
            self.returned_to_background = (
                not saturated
                and not reason
                and np.max(np.abs(z[self.usable])) < max(5.0, config.pair_sigma)
            )
        self.recent.append(features)
        can_learn = not frozen and not reason and not saturated
        if can_learn:
            self.quiet.append((frame, features))
        status = "armed" if ready else "warming"
        line_scores = np.where(
            self.usable[: len(self.lines)], z[: len(self.lines)], np.nan
        )
        return Result(
            bool(reason), None, float(score), reason, status, line_scores, saturated
        )
