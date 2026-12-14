<p align="center"><img src="docs/images/maya-mean-hero-v01.png" width="820" alt="FulgurSpec with the Spectral Horizon icon and the measured Maya2000Pro equal-event spectrum from 710 to 895 nm"></p>

# FulgurSpec

FulgurSpec records time-stamped spectra of atmospheric lightning with the Ocean Optics Maya2000Pro and USB650. Each station compares incoming scans with the preceding sky background, then saves the raw spectra and signed excess around a flash. When the instruments run on separate computers, a trigger on either station can recover the same interval from both instruments' temporary recordings.

The banner shows the Maya2000Pro spectrum averaged over **18 optical trigger windows** from one nighttime storm. Sixteen windows showed convincing multi-line lightning emission and two remain unclassified. Each window contributes once, including both peaks of a multi-pulse event. The line near 777.4 nm is the neutral oxygen triplet. The labels mark reference wavelengths of features that can contain multiple transitions. [Native data and averaging method](examples/maya-event-equal-mean-v01.md)

## Start recording

For fireball searches, open **Launch_Meteor.cmd** and follow the [meteor field guide](docs/meteor.md). Both instrument cards use the meteor presets and retain full-frame scratch.

Extract the station kit on each computer. On Windows, open **Launch_FulgurSpec.cmd**. The console starts in **Simulation**. To inspect a measured flash, select **Recorded example** on an instrument card, choose a local output folder and start the replay. The bundled Maya and USB650 examples cover the same nine seconds. You can inspect them while LightKeeper continues to use the spectrometers.

For a hardware run, release the instrument in LightKeeper, select **Hardware** on its FulgurSpec card, enter the serial number and choose a local output folder. Make a short checkout recording before starting the overnight observation. [Two-station field guide](docs/field-guide.md) · [Driver setup and command-line recording](docs/station-acquisition.md)

### Updating the two-instrument Windows station

Once this version is published on GitHub, install from **Command Prompt** with Git for Windows. On the existing portable station, open Command Prompt in the parent folder containing `runtime` and `usb_deps`. The new launcher creates its own folder and can coexist with the old USB650 application.

```bat
git clone https://github.com/Fisicas/FulgurSpec.git FulgurSpec-Launcher && FulgurSpec-Launcher\Update_and_launch.cmd
```

For subsequent sessions double-click **Update_and_launch.cmd** in that clone or make a desktop shortcut to it. Each launch checks the **main** branch for a new commit. An updated source tree and Python environment are prepared under `%LOCALAPPDATA%\FulgurSpec\updates`. The launcher checks dependency versions, loads the USB library and renders the bundled storm mean before selecting the build. A failed update or offline launch reuses the previous verified installation. The first installation requires access to GitHub.

The portable station reuses copies of its existing Python and USB libraries. On a fresh station, install standard 64-bit Python 3.12 with its Windows launcher, or set `FULGURSPEC_PYTHON` to the full path of a regular Python 3.12 interpreter. The managed launcher builds a private virtual environment and installs both stations’ Python requirements when needed. The Maya still requires the vendor OceanDirect SDK and the USB650 requires its working Windows driver.

Existing recorder processes and recovery tasks keep their original build paths. Prior builds stay on disk for that reason. Start the updated console between runs when you want to use new acquisition code. For a fixed version with no startup update check, open **Launch_FulgurSpec.cmd** from the extracted station kit.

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

Select **Storm example** to inspect the same measured mean shown in the banner. The light view covers the USB650 wavelength range, including the much weaker Hα feature at 656.3 nm. The dark view expands the near infrared so the adjacent nitrogen and oxygen peaks are easier to distinguish.

![FulgurSpec light appearance showing the measured Maya2000Pro mean across the USB650 wavelength range](docs/images/maya-mean-light-v01.png)

![FulgurSpec dark appearance showing the same mean from 710 to 895 nm](docs/images/maya-mean-dark-v01.png)

## Reading a lightning spectrum

A single lightning flash can contain several strokes. In 1968, Richard Orville used high-speed slitless spectrographs to follow the changing spectrum of a return stroke. FulgurSpec’s 50 ms exposures can separate some successive optical pulses, but an individual exposure integrates the rapid evolution within a stroke. For diagrams of the stages of a ground flash and an explanation of its flicker, see Georgia State University’s HyperPhysics. [Orville (1968), Part I](https://doi.org/10.1175%2F1520-0469%281968%29025%3C0827%3AAHSTRS%3E2.0.CO%3B2) · [HyperPhysics: Lightning Sequence](https://hyperphysics.phy-astr.gsu.edu/hbase/electric/ligseq.html) · [HyperPhysics: Flashes and strokes](https://www.hyperphysics.phy-astr.gsu.edu/hbase/electric/lightning2.html)

Orville and Henderson (1984) measured absolute spectral irradiance from cloud-to-ground lightning over 375–880 nm using 150 or 300 ms integrations. Their Figure 5b is a useful comparison for our storm mean. Look for the recurring features near 746.8, 777.4, 844.7 and 868.3 nm in successive flash spectra. Wavelengths can be compared directly at this scale. A comparison of relative line strengths also needs the wavelength-dependent response of our fiber, optics and detector. [Orville & Henderson (1984), spectra and observing method](https://journals.ametsoc.org/view/journals/atsc/41/21/1520-0469_1984_041_3180_asimol_2_0_co_2.xml)

A recent comparison comes from JUICE. During its Earth flyby, the MAJIS imaging spectrometer detected neutral oxygen and nitrogen emission from terrestrial lightning. The figure below shows why two instruments can agree on the identity of a feature yet measure different peak heights and widths. In each panel, the blue points are the observation and the red curve includes the instrument response. This distinction matters when comparing Maya2000Pro and USB650 spectra normalized at O I 777.4 nm. [D’Aversa et al. (2026), section 3.2 and Figure 6](https://angeo.copernicus.org/articles/44/435/2026/)

![Published MAJIS observations and modeled instrument response for oxygen near 777 nm and nitrogen near 870 nm](docs/images/daversa-2026-fig6.png)

Figure 6 from Emiliano D’Aversa et al., *Spectroscopic detection of terrestrial lightning from space by JUICE-MAJIS during Earth Gravity Assist*, © the authors 2026. Reproduced unchanged under CC BY 4.0. [Original article](https://doi.org/10.5194/angeo-44-435-2026) · [Original figure](https://angeo.copernicus.org/articles/44/435/2026/angeo-44-435-2026-f06-web.png) · [License](https://creativecommons.org/licenses/by/4.0/)

## Post-storm analysis

- **Two optical stations.** The pairing tool reads completed event files and the temporary scratch from both runs. It retains the separate native axes and raw samples, builds an independent pre-window control for each side and records source pulse IDs. Timing tolerances and signed clock corrections are explicit. [Field guide](docs/field-guide.md)
- **Thunder.** Import a separate PCM WAV, UTC synchronization marks and onset picks. The analysis reports candidate travel-time and acoustic-distance intervals and preserves ambiguous matches. [Audio timing and commands](docs/thunder.md)
- **Satellite.** Match local pulse intervals against NOAA GLM Level 2 group or flash records from downloaded LCFA granules. Output includes quality-screened matches, source IDs, centroid distances and time coverage. Diffuse optical spectra can record in-cloud or ground-connected activity. Classifying individual discharges requires additional information. [GLM workflow](docs/field-guide.md) · [NOAA GLM definitions](https://vlab.noaa.gov/web/geostationary-lightning-mapper/products)

## Data, tests and status

The banner and both console screenshots use the December 6 Maya2000Pro storm mean. The bundled single-event replay and the small Spectral Horizon icon trace come from the earlier December 4 LightKeeper observations. [December 6 storm mean](examples/maya-event-equal-mean-v01.md) · [Icon trace provenance](examples/storm-composite-v01.md) · [Replay data](examples/README.md)

The repository includes source and station launchers, tests, analysis utilities and a Windows icon. OceanDirect requires a separate vendor installation. [Field and replay validation](docs/validation.md) · [Inherited software notice](docs/LICENSE-LightKeeper.txt) · [Software license](LICENSE)

Run from this folder with Python 3.12 and Tk. Install the packages in `requirements.txt` for the console and replay tools, or `requirements-usb650.txt` on a USB650 hardware station. The test suite also uses pytest. Source checkouts and the portable station kit use the same commands.

```powershell
python -B -X utf8 -m pytest -q
python -B -X utf8 -m fulgurspec
```

### Covered reference and event review

When starting a hardware station, cover the optical input and choose **Yes** to
collect 32 scans at the selected integration time. At 50 ms this is 1.6 s of
exposure plus readout. Uncover the input and confirm when prompted. Choose **No**
to proceed directly to sky acquisition. The run stores all covered scans, their
host read-return timestamps, hardware settings, wavelength axis, pixel mask and
per-pixel median in `covered_dark.npz`. These are detector counts as delivered by
the driver, with its configured corrections. The live spectrum and the review
pane's scan and sky traces subtract the covered median. Saved event files also
carry that median. The recorder preserves the original counts. The event excess
uses the median of accepted pre-trigger sky scans, frozen through the event.
Post-trigger scans provide context. A covered reference taken later cannot
establish the detector offset at the start of an earlier run.

**Review events** follows the selected station on first open and lists newly
completed files while you browse. The station's **Events** button switches to
that run. To review from a separate process while another instance records, run
`Launch_FulgurSpec.cmd --review "O:\FulgurSpec\your-run-folder"`.

To watch a running station in a separate, read-only window, use `Launch_FulgurSpec.cmd --monitor "O:\FulgurSpec\your-run-folder"`. This window reads the live status and completed events. Older station versions supply the latest preview only.

## Unattended storm recovery (Windows)

In the station's **Setup**, select **Recover this storm after interruption or Windows sign-in** and set **End storm after (hours)**. Start on the instrument card. The duration starts when you arm the station and defaults to 12 hours. Start each observing session explicitly. **Stop** disarms recovery. When all active stations use recovery, closing the display leaves acquisition running. Reopen the same installation under the same Windows account to reattach. Direct recording remains available with recovery off.

Keep the application and its interpreter installed at stable local paths on the PC. The selected recording volume may be external. Each armed storm has a local job in `%LOCALAPPDATA%\FulgurSpec\storms` (or `FULGURSPEC_HOME\storms`), a supervisor, and a least-privilege Windows task for the signed-in user. The task checks once a minute and at sign-in. After reboot, sign in to that account. The task is removed after disarming. Its presence and the startup log can be checked in Task Scheduler and the job's `recovery.log`. A registration failure is reported before acquisition starts.

A failed worker is retried with backoff up to a minute. A replacement supervisor adopts a surviving worker. The station verifies the recording volume and matches the instrument serial. A recovered segment has its own directory, fresh pre-flash sky history, and a `segment_link.json` linking it to the storm. The interval uses the previous **last reported** UTC read and the first new read, so it includes any frames between the last status update and the interruption. A crash can leave the last event or HDF5 file incomplete. Earlier segments are preserved. Stop or expiry during a drive outage disarms recovery locally.

After an interruption, a previously completed covered reference is reused only if its hardware metadata, wavelength axis and mask match. Reopening the app allows the operator to confirm an uncovered input if a dark collection was interrupted. Automatic recovery never takes a fresh covered dark.

### Live trace persistence

Choose **Off** or **1–10 s** beside **Live spectrum**. The initial setting is 1 s, and the station remembers your choice. With persistence enabled, only the strongest triggered scan per preview interval is drawn and fades over the selected time. Quiet periods leave a blank plot once the last flash expires. Choose **Off** to watch the current sky spectrum continuously. Both live and event views initially show the USB650 calibrated range (339.86–1025.03 nm). Choose **Full spectrum** to inspect the detector edges. All acquisition, event detection and native spectrum storage use the full instrument axis. The preview is sampled in wavelength and updated about twice a second. Use **Review events** for the full native-pixel spectra and individual exposures. Persistence has no effect on the saved counts, trigger thresholds or integration time.

## Compact two-station archive

Enable **Keep scratch copy for paired events** on both stations during acquisition. After both recorders close, open **Review events → Compact archive…**, choose one closed run segment from each station, then select a new ZIP destination. The exporter groups pulse intervals from either station within 1 s and retains both stations' native spectra, timestamps, masks, local quiet backgrounds and signed excess where coverage supports it. Each window includes 2 s of context on either side. Coverage warnings travel with the paired data; a station that was offline has no spectrum for that interval.

The ZIP includes the local events, run metadata, full frame indexes, quiet checkpoints, covered references when present, and eleven float32 line/band measurements per scan. The exporter verifies paired windows against source counts and reads back the SHA-256 of each ZIP payload before publishing the file. Both scratch files stay on their original drives. After a restart, export each overlapping pair of run segments. Complete the external-trigger or audio review before deciding whether to retire full-frame scratch.

From the station folder, run `python -m fulgurspec.archive RUN_A RUN_B NEW_ARCHIVE.zip`. The CLI accepts a measured clock offset for each host with `--add-clock-offset-ms A B`. The GUI uses the original host timestamps. Extract the ZIP to browse either station's local events in FulgurSpec; partner-only spectra are in `paired.h5`, with station A/B mapping in `manifest.json`.

The event viewer's **900 nm to limit** region extends to the last valid pixel on the selected detector. Its markers are published lightning multiplet references. [Published near-infrared lightning spectra](https://doi.org/10.1029/JD094iD11p13249)

### Rolling compaction on one computer

On the Record tab, configure both cards, then choose **Start paired blocks…**. Confirm automatic release to begin. Both instruments must use the same computer and recording folder. Compaction runs throughout the session, so it can reclaim space before the disk becomes critically low. Individual **Start** buttons still support continuous scratch for retrospective thunder or external-trigger searches. Choose the mode before starting acquisition.

Each station seals 60-second blocks on the shared monotonic read-return clock. A background worker checks the preceding and following sealed blocks as well as the current block for triggers on either station. It retains both native spectra within ±4 s of every triggered read, extended for longer configured background/pre/post windows and by one nominal exposure for timing uncertainty. UTC and monotonic timestamps are preserved. Sequential reads and sufficient time coverage on both stations are required. The first and last blocks, missing partners, gaps and incomplete writes keep their scratch. A restarted recorder retains continuous scratch in its new segment. Start a fresh pair to resume automatic compaction across both stations.

Under the recording folder, **paired_…/pair-EPOCH.h5** contains **maya** and **usb650** groups. Each has its native wavelength axis, valid mask, full frame index and trigger flags. Row *j* of `counts` belongs to row `retained_rows[j]` in `frames`. Quiet-only validated blocks have an empty counts dataset. For a flash at a boundary, read neighboring epochs in time order, including any retained station scratch. The original station run folders hold event files, local backgrounds, covered references and quiet checkpoints. Keep those folders alongside the paired directory.

Each completed product is closed, reopened, and checked against both sealed sources, including a byte comparison of every retained spectrum. The compact file is flushed to disk and published before those two scratch files are released. An active block is never eligible. Allow room for the open blocks, look-ahead, and one temporary paired product. A failed verification leaves both scratch blocks available. A failure between the two removals leaves the verified product and any remaining scratch. Quiet native spectra outside retained windows cannot subsequently be recovered from a compacted block.

### Continuous scratch and queued export on one computer

Start Maya2000Pro and USB650 from their separate station cards with the correct serials and **Keep scratch copy for paired events** enabled on both. New scratch spectra use lossless HDF5 compression as frames arrive (shuffle, gzip level 1 and per-chunk checksum). The original pixel type, counts and timestamps are preserved. Compression reduces the continuing write volume; it cannot retroactively reclaim space from a previously created raw HDF5 dataset. A common host clock simplifies pairing, although the detectors still expose and return scans independently.

While both record, select **Queue paired archive…** on the Record tab. Choose a new ZIP on a volume with space for the temporary paired product and final archive. A separate process waits for these two segments to stop, checks that their times overlap, cross-references both trigger catalogs, verifies both sources against the paired spectra, and checks the ZIP payloads. Its log sits next to the ZIP. Closing the display leaves the job running. A reboot interrupts the export process; use **Compact archive…** for the completed segments after restarting.

The default **No** at the release prompt keeps both scratch files. **Yes** authorizes removal of those two specific scratch files only after successful verification with zero station-window warnings. Interrupted, replaced or restarted segments remain available for manual review. On a multi-segment storm queue each overlapping pair as needed, retaining scratch until all partners and external audio times are reconciled. An exhausted destination or failed validation leaves the originals intact. Live acquisition still needs free space through the end of the run; choose a larger or separate recording volume when necessary.

## Citation

<img src="docs/images/storm-window-v03/a-spectral-horizon-176.png" width="40" height="40" align="left" alt="Spectral Horizon">

Nelson, Michael Raymond (2026). *FulgurSpec* (version 0.4.0) [Computer software]. [Machine-readable citation](CITATION.cff) · [Scientific references](docs/scientific-foundations.md)
