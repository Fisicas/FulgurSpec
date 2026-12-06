<p align="center"><img src="docs/images/fulgurspec-storm-window-social-v04.png" width="820" alt="FulgurSpec with the Spectral Horizon icon and the mean lightning emission spectrum from 710 to 895 nm"></p>

# FulgurSpec

FulgurSpec records time-stamped spectra of atmospheric lightning with the Ocean Optics Maya2000Pro and USB650. Each station compares incoming scans with the preceding sky background, then saves the raw spectra and signed excess around a flash. When the instruments run on separate computers, a trigger on either station can recover the same interval from both instruments' temporary recordings.

## Start recording

Extract the station kit on each computer. On Windows, open **Launch_FulgurSpec.cmd**. The console starts in **Simulation**. To inspect a measured flash, select **Recorded example** on an instrument card, choose a local output folder and start the replay. The bundled Maya and USB650 examples cover the same nine seconds. You can inspect them while LightKeeper continues to use the spectrometers.

For a hardware run, release the instrument in LightKeeper, select **Hardware** on its FulgurSpec card, enter the serial number and choose a local output folder. Make a short checkout recording before starting the overnight observation. [Two-station field guide](docs/field-guide.md) · [Driver setup and command-line recording](docs/station-acquisition.md)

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

The recording view shows the live spectrum, frame cadence and acquisition status for each station. Each instrument has its own exposure, thresholds, station metadata and clock settings. Open a completed file in **Review events** while the next flash is being recorded. Select a pulse or step through its frames to compare the raw spectrum with its pre-flash median and inspect the signed excess at the marked line positions.

Use **Appearance** at the top of the console to follow the Windows app color setting (**System**) or select **Light** or **Dark**. Each station remembers its choice. You can switch while recording or while stepping through a saved event.

![FulgurSpec recording two independent 50 ms simulated instruments](docs/images/fulgurspec-record-v01.png)

![FulgurSpec showing the same measured flash and pre-flash background in Light and Dark modes](docs/images/fulgurspec-appearance-v01.png)

## Post-storm analysis

- **Two optical stations.** The pairing tool reads completed event files and the temporary scratch from both runs. It retains the separate native axes and raw samples, builds an independent pre-window control for each side and records source pulse IDs. Timing tolerances and signed clock corrections are explicit. [Field guide](docs/field-guide.md)
- **Thunder.** Import a separate PCM WAV, UTC synchronization marks and onset picks. The analysis reports candidate travel-time and acoustic-distance intervals and preserves ambiguous matches. [Audio timing and commands](docs/thunder.md)
- **Satellite.** Match local pulse intervals against NOAA GLM Level 2 group or flash records from downloaded LCFA granules. Output includes quality-screened matches, source IDs, centroid distances and time coverage. Diffuse optical spectra can record in-cloud or ground-connected activity. Classifying individual discharges requires additional information. [GLM workflow](docs/field-guide.md) · [NOAA GLM definitions](https://vlab.noaa.gov/web/geostationary-lightning-mapper/products)

## Data, tests and status

The examples come from a December 4 LightKeeper observation. The social preview plots the equal-weight mean of 56 Maya lightning-candidate windows. Each contributes one background-subtracted spectrum averaged over 20 scans of 50 ms each. The **Spectral Horizon** icon draws that same unsmoothed mean beneath the lightning channel. [Spectrum and provenance](examples/storm-composite-v01.md) · [Spectral Horizon artwork](docs/storm-window.md) · [Replay data](examples/README.md)

The repository includes source and station launchers, tests, analysis utilities and a Windows icon. OceanDirect requires a separate vendor installation. [Field and replay validation](docs/validation.md) · [Inherited software notice](docs/LICENSE-LightKeeper.txt) · [Software license](LICENSE)

Run from this folder with Python 3.12 and Tk. Install the packages in `requirements.txt` for the console and replay tools, or `requirements-usb650.txt` on a USB650 hardware station. The test suite also uses pytest. Source checkouts and the portable station kit use the same commands.

```powershell
python -B -X utf8 -m pytest -q
python -B -X utf8 -m fulgurspec
```

## Citation

<img src="docs/images/storm-window-v03/a-spectral-horizon-176.png" width="40" height="40" align="left" alt="Spectral Horizon">

Nelson, Michael Raymond (2026). *FulgurSpec* (version 0.2.0) [Computer software]. [Machine-readable citation](CITATION.cff) · [Scientific references](docs/scientific-foundations.md)
