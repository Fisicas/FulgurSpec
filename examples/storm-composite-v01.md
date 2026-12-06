# December 4 storm spectrum

The FulgurSpec artwork uses the arithmetic mean of **56 distinct Maya2000Pro event windows** on December 4, 2026. Each window contributes one measured one-second spectrum, averaged from 20 unsaturated 50 ms scans. These are 1,120 scans across 56 separate observing intervals. The horizontal forest view used a 600 µm fiber behind a screen. The USB650 observed the cloud field through different optics and has a different detector response. Its counts are kept separate. [Composite data](maya_storm_composite_1s_v01.npz) · [Export script](../tools/build_storm_composite.py)

## Which events contributed

The closed Maya run contains 43,249 one-second means from 06:29:45 to 18:30:34 EST and 50,393 individually saved burst scans. The four-line screen found 63 positive blocks and 13 positive burst scans, grouped into 56 candidate windows from 10:14:29 to 12:37:58 EST. A single window can contain multiple discharges. Selection required excess at the O I 777 nm, N I 822 nm, O I 845 nm and N I 868 nm complexes. Their prominence in this average is therefore partly a consequence of selection. Flashes outside the screen's sensitivity or between exposures can be missed.

All 55 historical event windows survive a final-run reanalysis. One additional window at **11:09:42.805 EST** narrowly passes. The closing covered-detector dark used in the screening normalization puts its limiting 821 nm score at 5.0014. With the opening dark it scores 4.9746 against a threshold of 5. Keeping the opening dark across the full run recovers the original 55 windows. For the displayed spectrum every event has a local sky background. The covered-dark choice affects membership only.

GOES-19 provides independent evidence of lightning during the additional window. Within its unexpanded one-second interval and 30 km of the observing site, 33 quality-zero GLM optical groups share one parent flash (ID 33863). The satellite association uses the recorded host time and group centroid positions. [NOAA source granule](https://noaa-goes19.s3.amazonaws.com/GLM-L2-LCFA/2026/338/16/OR_GLM-L2-LCFA_G19_s20263381609400_e20263381610000_c20263381610019.nc)

The data archive supplies both ID systems. Closed-run IDs 1–6 coincide with historical IDs 1–6. Closed ID 7 is the additional candidate and has historical ID 0, meaning unassigned. Closed IDs 8–56 map to historical IDs 7–55. The earlier single-flash social preview uses historical event 10 (closed ID 11).

## Exposure and subtraction

For each candidate, the script selects the unique block with midpoint nearest the catalog representative time and verifies that the block contains that time to the catalog's millisecond precision. All 56 choices are distinct. Seven representative times come from individual frames, including five windows with no qualifying one-second block. Their corresponding one-second measurements enter the average even when individually weak. The largest midpoint offset is 399.2 ms. Block durations span 0.9982–1.0010 s.

Each event's background is the per-pixel median of 32–37 unsaturated one-second means from the same recording segment, acquired with the same 50 ms integration. Control midpoints fall 2.0–20.2 s from the selected midpoint, on both sides. The selection excludes control intervals intersecting any catalog event's entire time support expanded by 0.5 s at either edge, with a further millisecond allowed at its end for timestamp truncation. There are 2,000 control references to 1,859 distinct background blocks. Nearby events can share controls.

At each pixel the script subtracts this local background from the event block mean and averages the **signed differences**, giving every event weight 1/56. The ordinate is detector counts per constituent 50 ms scan. The pixel order, device axis and same-serial November 1 Hg/Ar air-wavelength solution are retained. The plotting mask excludes 26 flagged hot or cold pixels from 2,068 native channels. No spectral smoothing, resampling, registration, continuum fitting, peak normalization, response correction or extinction correction enters the numerical mean. Optical colors in the icon are artistic.

## What contributes to the trace

| Quantity | Observed value |
| --- | ---: |
| Mean at the brightest valid native pixel in the O I 777 nm feature (777.1134 nm) | 171.70 counts/scan |
| Across-event median at that same pixel | 97.46 counts/scan |
| Across-event 16th–84th percentiles at that pixel | 49.41–312.41 counts/scan |
| Fraction of the summed 777.1134 nm excess from the brightest event (historical 10) | 8.84% |
| Change in the 777.1134 nm mean when the marginal candidate is omitted | +1.30% |

The tabulated wavelength identifies a sampled maximum. The spectrometer blends the individual O I triplet components. In the relatively quiet 670–705 nm interval, neighboring-pixel scatter measures **0.298 counts/scan** for this mean, **2.354 counts/scan** for the median individual event's scatter, and **3.470 counts/scan** for the previous single-event preview. The estimator is 1.4826 × MAD of differences between adjacent valid channels divided by √2, using 75 adjacent pairs. It measures fine-scale variation in that interval. Absolute calibration, background drift and shared event-selection effects require separate treatment.

## Reproduction

The NPZ includes the per-event differences and backgrounds, both ID systems, source basenames, event and background file indices and row numbers, measured timing and scan counts. For event index `i`, slice the flat control arrays from `control_offsets[i]` to `control_offsets[i+1]`. UTC nanoseconds are host timestamps. Embedded SHA-256 values identify both catalogs, the calibration, the run metadata and the three hourly data files contributing spectra. The numerical export used NumPy 2.5.3 and h5py 3.16.0 on Windows.

From the repository directory with the original archive available, use the following PowerShell commands to write a fresh copy.

```powershell
$analysis = '..\lightning_analysis_2026-12-04_v01'
$run = 'O:\LightKeeper\2026-12-04_Forest_Maya2000Pro_600um_50ms_backoff_unattend_day_03_v01'
$closed = Join-Path $analysis 'closed_maya_screen_art_v01\event_catalog.csv'
$original = Join-Path $analysis 'dual_storm_v01\maya\event_catalog.csv'
$calibration = '..\calibrations\2026-11-01_UVC_germicidal_Hg_Ar_fill_v01\calibration.json'
python -B -X utf8 tools/build_storm_composite.py $run $closed $calibration $original .\storm-mean-rebuilt.npz
```
