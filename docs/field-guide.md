# FulgurSpec two-station field guide

## Before instrument handoff

On either PC, the **Appearance** selector applies to the recorder controls, live spectrum and event reviewer. **System** is the default and follows the Windows app color setting while the console is open. Choose **Light** or **Dark** for a fixed appearance on that account. You can change it during acquisition or with a saved pulse selected. Each station stores the choice in its own user profile. Standard file pickers and Windows message boxes use the operating system's dialog appearance.

Extract the complete source folder onto each station's local drive. Use the Python that already works with LightKeeper on that computer if it includes Tk, NumPy, h5py, Matplotlib and Pillow with ImageTk. The December 4 configuration used a Windows 11 Maya station with OceanDirect and a Windows 10 USB650 station with pyseabreeze. The application starts in **Simulation**. Choose **Recorded example** to replay a real December 4 spectrum on either instrument tab. A replay or simulation uses no spectrometer. Enter a writable local destination outside the source directory.

On Windows, double-click `Launch_FulgurSpec.cmd`. To check which kit you extracted, run `.\Launch_FulgurSpec.cmd --version` in its folder. It looks for an interpreter using `FULGURSPEC_PYTHON`, the earlier `LIGHTNINGKEEPER_PYTHON` setting, the kit's `.venv`, `LIGHTKEEPER_PYTHON`, the shared scientific environment, then `py -3.12`. On the Maya computer, these PowerShell commands check the station and open FulgurSpec with the shared environment.

```powershell
$science = "$env:USERPROFILE\.venvs\codex-science-v1\Scripts\python.exe"
& $science -B -X utf8 -m fulgurspec.preflight maya --hours 10
& $science -B -X utf8 -m fulgurspec
```

On the USB computer run `-m fulgurspec.preflight usb650` with that station's interpreter. The software can reuse the existing LightKeeper USB dependencies. For a separate environment, run `py -3.12 -m venv .venv` from this folder, then `.\.venv\Scripts\python.exe -m pip install -r requirements-usb650.txt` on the USB station or use `requirements.txt` for Maya. Keep the working USB driver and the existing OceanDirect installation. The prerequisite check reads software paths and available space without enumerating USB. A successful check still needs a physical acquisition after the handoff. [Driver details](station-acquisition.md)

## Start a station

1. Prepare the optics and microphone before the storm arrives. Record the actual sight line, diffuser, window/screen, fiber core, orientation and changes from the previous storm. Record an audible UTC timing reference near the start and end of the microphone file, with known timing uncertainty. A common recording label helps connect the files from all three devices.
2. When ready to hand off, use LightKeeper's own interrupt/resume-later or scheduled completion control. Verify its recorder releases the local spectrometer and its next scheduled acquisition will not compete overnight. Each storm recorder opens one serial explicitly.
3. On the appropriate recorder card choose **Hardware**, enter the serial shown in LightKeeper, and select 50 ms. Enable **Keep scratch copy for paired events** on **both** computers. Record station/optics notes and optional NTP server or measured clock offset in Setup. Enter clock offsets as reference UTC minus host time. Timestamp comparisons retain the original values.
4. Run a short hardware checkout in a new folder. After warm-up, check for advancing frame counts, a plausible wavelength axis and background level, stable return cadence, no increasing dropped-frame count, and adequate free space. Stop it cleanly. While indoors, a brief broadband light pulse into the optical field can exercise the broadband trigger; label this run as an instrument check. Start the actual storm in another run folder.
5. Continuous acquisition spans all file-write batches. The default 0.75 s pre-trigger context and 1 s post-trigger context preserve surrounding frames. A separate 2 s quiet history supplies the background. Weak early pulses during initial warm-up can be recovered from scratch if there is an external or partner time. At dawn, look for ambient clipping especially on USB. If needed, end the segment, lower the integration time and begin a new segment. The application keeps the requested integration fixed.

For ten hours at 20 frames/s, the uncompressed scratch counts require approximately **11.9 GB** on the Maya PC (2,068 formatted float64 values per frame) and **3.0 GB** on the USB PC (2,048 native uint16 values per frame), including an allowance for frame indices. Budget additional disk for event files, the session index and filesystem overhead. Event volume depends on threshold crossings. The scratch size scales with measured frame rate.

## After the storm

Stop each recorder with **Stop**, then confirm the final status and open a completed event in **Review events**. Restart or resume the intended morning LightKeeper schedule and confirm that it is acquiring again. Copy the two complete storm run directories to one computer. Work from their closed files. Pairing accepts the directory names in either order, and labels its two inputs A and B.

```powershell
python -B -X utf8 -m fulgurspec.pair D:\Storm\Maya D:\Storm\USB650 D:\Storm\paired.h5
python -B -X utf8 -m fulgurspec.pair D:\Storm\Maya D:\Storm\USB650 D:\Storm\paired.h5 --verify-only
```

This builds a new archive around the union of pulses from either recorder. By default, pulses within one second are grouped for retrieval, and both stations' native spectra are retained with timing margin and extra context. Original event and pulse IDs remain in the output. A retrieval group can include several discharges. The pairing background uses preceding unsaturated, untriggered frames outside local event windows. Each station retains its native wavelength grid and clock. The `--add-clock-offset-ms A B` option applies measured per-host offsets. Try tighter matching only when the observed clock uncertainty justifies it.

Keep the original event and session files, clock logs, microphone file, anchor notes and paired output. The temporary `scratch.h5` on each host contains every accepted raw frame. Once pairing and readback have been checked, it can be removed to retain only the event spectra, selected partner spectra, controls and lightweight coverage records. If a night produced few triggers, retain scratch until quieter portions have been audited for weak or atypical discharges. The software never deletes scratch on exit.

## Satellite and audio comparisons

With local NOAA GLM-L2-LCFA NetCDF granules, set location and matching parameters explicitly. Supply the files covering the time of interest and neighboring granules at the edges. The matcher retains quality-zero groups or flashes, source granule, record ID, centroid distance, time interval and all plausible matches. It records incomplete supplied time coverage for unmatched pulses. For example, with `$latitude` and `$longitude` set to the measured station coordinates:

```powershell
python -B -X utf8 -m fulgurspec.glm D:\Storm\Maya D:\Storm\glm_groups.csv D:\Storm\NOAA --latitude $latitude --longitude $longitude --radius-km 30 --tolerance-s 1
```

Audio association takes the external PCM WAV, recorded UTC/sample anchors, picked onset samples, optical run(s), and timing and propagation uncertainties. It preserves ambiguous and unmatched associations. [Microphone setup and commands](thunder.md) · [NOAA GLM product](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC01527)
