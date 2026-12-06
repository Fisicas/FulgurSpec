<p align="center"><img src="docs/images/fulgurspec-storm-window-social-v02.png" width="820" alt="FulgurSpec Storm Window badge and the measured mean near-infrared spectrum of 56 December 4 Maya event windows"></p>

# LightningKeeper

Record native, time-stamped spectra of atmospheric lightning with an Ocean Optics Maya2000Pro or USB650. Each station acquires continuously, detects optical transients against the preceding sky, and archives individual scans around each event. A second station can recover the same interval from its temporary full-frame copy even when its own detector missed the flash. The application runs locally on separate computers.

## Start recording

Extract the complete folder onto each station. On Windows, open **Launch_LightningKeeper.cmd**. The console starts in Simulation. Choose **Recorded example** to try a measured 50 ms flash. For an observing run, release the serial in LightKeeper, select **Hardware** on the appropriate instrument card, enter the serial, choose a local output directory, and start the recorder. Review a short checkout file before the overnight run. [Two-station field guide](docs/field-guide.md) · [Driver setup and headless commands](docs/station-acquisition.md)

| First-night setting | Default |
| --- | --- |
| Integration | Fixed 50 ms on both instruments, one scan per read, zero boxcar |
| Background | Median of the most recent 2 s of accepted quiet frames, at least 12 frames to arm |
| What starts an event | O I 777 nm at 8 local robust noise units, any two supported line complexes at 5 each, or a rapid excess in two broadband channels at 8 each |
| What is saved | Individual raw scans from 0.75 s before the trigger through 1 s after the last trigger, signed background-subtracted spectra, pre-flash controls, wavelength, masks and pulse times |
| Quiet intervals | Lightweight timing and quality index for every accepted scan and a quiet spectrum about once per minute |
| Two-station retention | Temporary full-frame scratch enabled in the desktop console. Pair the closed runs after the storm, verify coverage and retained spectra, then discard scratch when ready. |

The 50 ms choice has measured precedent on both deployed spectrometers. A shorter 20 ms exposure is available for a timing or dawn-background trial. Distinct emissions that fall within one exposure appear together in that frame. [Scientific foundations and timing literature](docs/scientific-foundations.md)

## Console and event review

The recording view shows each worker's state, progress, live spectrum and acquisition health. Each device has its own exposure, thresholds, station metadata and clock settings. The event reviewer opens a completed file while the recorder continues. It shows the raw spectrum against the pre-flash median, the signed excess, recognized line positions and a pulse timeline. Select a pulse or step through its frames. The screenshot displays a measured flash from December 4.

Use **Appearance** at the top of the console to follow the Windows app color setting (**System**) or select **Light** or **Dark**. Each station remembers its choice. You can switch while recording or while stepping through a saved event.

![Record page showing two independent 50 ms simulated instruments and live acquisition status](docs/images/record.png)

![The same measured event frame with its pre-flash background, signed excess spectrum and pulse timeline in Light and Dark modes](docs/images/appearance-comparison-v01.png)

## Post-storm analysis

- **Two optical stations.** The pairing tool reads completed event files and the temporary scratch from both runs. It retains the separate native axes and raw samples, builds an independent pre-window control for each side and records source pulse IDs. Timing tolerances and signed clock corrections are explicit. [Field guide](docs/field-guide.md)
- **Thunder.** Import a separate PCM WAV, UTC synchronization marks and onset picks. The analysis reports candidate travel-time and acoustic-distance intervals and preserves ambiguous matches. [Audio timing and commands](docs/thunder.md)
- **Satellite.** Match local pulse intervals against NOAA GLM Level 2 group or flash records from downloaded LCFA granules. Output includes quality-screened matches, source IDs, centroid distances and time coverage. Diffuse optical spectra can record in-cloud or ground-connected activity. Classifying individual discharges requires additional information. [GLM workflow](docs/field-guide.md) · [NOAA GLM definitions](https://vlab.noaa.gov/web/geostationary-lightning-mapper/products)

## Data, tests and status

The two bundled nine-second replay records contain single-scan spectra and read-return times from the same flash. The FulgurSpec social preview shows the equal-weight mean of 56 Maya candidate windows from the completed December 4 record. Each contributes one background-subtracted spectrum averaged over 20 scans of 50 ms each. The three Storm Window icon studies use that same measured curve. [Storm spectrum and provenance](examples/storm-composite-v01.md) · [Compare the icon studies](docs/storm-window.md) · [Single-flash replay data](examples/README.md)

The repository includes source and station launchers, tests, analysis utilities and a Windows icon. OceanDirect requires a separate vendor installation. [Field and replay validation](docs/validation.md) · [Inherited software notice](docs/LICENSE-LightKeeper.txt) · [Software license](LICENSE)

Run from this folder with Python 3.12. The GUI uses Tk, NumPy, h5py and Matplotlib. The full test suite also uses pytest. Source checkouts and the portable source archive have the same layout.

```powershell
python -B -X utf8 -m pytest -q
python -B -X utf8 -m lightningkeeper
```

## Citation

Nelson, Michael Raymond. *LightningKeeper: Continuous event-triggered lightning spectroscopy*, version 0.1.1 (2026). Local development version. Cite the version used together with the primary references relevant to the measurement. [Machine-readable citation](CITATION.cff) · [Scientific references](docs/scientific-foundations.md)
