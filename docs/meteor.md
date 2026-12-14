# Meteor mode

Use **Launch_Meteor.cmd**, or select **Meteor** under **Detection mode** on the Record tab. The preset applies to both idle cards. The standard console opens in simulation. Verify the source, serial, current optics, pointing and recording folder before pressing each individual **Start**. The text "Bare fiber, approx. 85 deg elevation" is an editable planning assumption. Record the actual azimuth, window, obstruction and core if known.

## Before leaving the station

1. Check that LightKeeper has released each instrument and its next schedule does not overlap. Use an exFAT or NTFS recording volume. At 10 scans/s for 12 hours the two native scratch datasets plus indexes require approximately 9 GB in total, before events and overhead. A single Maya file can exceed the 4 GiB FAT32 limit. Check actual free space on each host.
2. Select **Hardware** on the applicable cards. Use **Setup** to review hours and clock settings. Meteor mode defaults to 12 h per recorder, 100 ms, no scan averaging and no smoothing. With recovery off, the timer runs from acquisition, after the covered reference. With recovery on, its deadline includes setup time. Recovery is optional. Keep the computer powered and awake.
3. Cover the input before accepting the prompt for 32 dark scans. Wait for the saved-reference message, uncover, then confirm. Repeat on the other instrument. The stored reference is for quality control and preview. It does not replace the local sky background. Check 1–2 minutes of quiet sky, measured cadence near 10 Hz, saturation, long intervals, queue drops and storage growth. If moving from a test to a science run, stop cleanly and start a fresh segment.
4. Keep both complete folders. Each scratch.h5 retains all accepted scans, including warmup and nontriggers. Never assume an empty event list means an empty night. The Meteor preset disables automatic paired-block pruning. Queued archives also preserve meteor scratch. Data can still be lost during outages, driver stalls or storage errors.
5. At the end check stopped status, the coverage index, clock_checks.jsonl and all event windows. Confirm clean closure before removing the drive or resuming another recorder. The GUI requests time.windows.com checks once per minute unless changed or cleared. Offsets are reference minus host. SNTP can fail and does not change the PC clock. Read returns are approximate times for exposure ends.

## Interpreting a trigger

A trigger selects a candidate interval. It cannot establish a fireball, a shower association or composition. Compare with independent sky imagery and check lightning, aircraft and local lights. Clock errors, different fields of view and sparse camera duty cycle limit coincidences. The background is the per-pixel median of preceding accepted scans in 5 seconds, minimum 12. The event saves 2 s of pre-roll and 5 s after the last trigger, where available. Signed excess is driver counts minus the frozen background on the original ascending wavelength axis in nm. There is no resampling, flux calibration or response correction. Maya keeps the existing vendor electrical-dark and nonlinearity corrections, USB650 keeps its native counts.

The original eight line features remain first in the score arrays. The additional templates are Mg I (516.73, 517.27, 518.36), Na I (589.00, 589.59), Fe I (526.95, 532.80, 537.15 separately), Ca II (393.37 and 396.85 separately), and Mg II (448.11 nm). Template positions are approximate. Equal component weights for an unresolved blend are a detection assumption. A blend contributes one vote. Each fit uses Gaussian components with 1.8 nm FWHM and a linear continuum over ±5 nm about the mean component wavelength, masked pixels excluded. At least two central samples must support a line.

- One scan can trigger from Mg I or Na I alone at 8 robust noise units, any two supported features at 5 each, O I 777 at 8 or the original rapid two-band trigger at 8. There is no sodium requirement.
- While armed, contiguous 2, 4, 8 and 16 scan metal-template averages are also tested, shortest first. Each uses only earlier controls outside the tested window. The longest available span depends on pre-roll, background history and timing. The scale is the larger of the single-scan robust scatter (minimum 1 count) divided by sqrt(N) and the robust scatter of overlapping reference means when at least 11 exist. Robust scatter is 1.4826 × MAD. Correlation, trial count and nonstationarity prevent interpreting these thresholds as calibrated Gaussian significance.
- An integrated trigger opens an event at the final contributing read. The prior contributing scans remain in pre-roll and are excluded from the frozen background. Within an open event only individual scans extend the trigger. A reason such as met_MgI_8 means an eight-frame Mg candidate. met_pair_1 includes at least one metal feature. The frame score can represent an integrated hit, while line_scores always describe individual scans. Inspect settings_json, line_components_nm_json and metal_templates_json for the recorded model.

## Reproduction

For an offline simulation with continuous scratch, use a new path and the station interpreter.

```powershell
python -B -X utf8 -m fulgurspec.acquire --backend sim --profile meteor --duration-s 13 --output .\runs\meteor_check_01
python -B -X utf8 -m pytest -q tests/test_meteor.py
```

CLI meteor acquisition forces scratch and defaults to 100 ms. Specify --duration-s 43200 for a 12-hour unattended run, --ntp-server time.windows.com for optional clock checks, and use the GUI for interactive covered scans. The default lightning mode remains available. A synthetic line injection verifies the software path only. Nighttime sensitivity, wavelength accuracy with the current optics, false-trigger rate and end-to-end hardware timing require field validation.
