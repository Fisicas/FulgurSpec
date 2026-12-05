# Running a recording station

Use one process and output directory per spectrometer. Each computer can run independently. Keep the shared storm identifier, local station identifier, viewing azimuth/elevation, fiber and window details in the station metadata. The device serial checks the requested instrument before the recorder sets its integration. Release that serial from LightKeeper first using its own controls. The recorder checks the local LightKeeper recorder's PID and takes an OS-managed lock against a second LightningKeeper recorder for the same serial.

## Drivers and exposure

- **Maya2000Pro** uses the installed OceanDirect SDK. On Windows the program searches `C:\Program Files\Ocean Optics\OceanDirect SDK` or the directory specified by `OCEANDIRECT_HOME`. The station configures normal triggering, one scan per read, boxcar width zero and vendor electric-dark and nonlinearity correction. It records the actual integration readback, correction flags and reported ADC ceiling. The lower supported integration limit is the larger of the SDK minimum and the 8 ms field-operation floor used for this model in LightKeeper.
- **USB650** uses the pinned pyseabreeze 2.11.0 adapter and the WinUSB/libusb driver that previously worked on the instrument computer. Install the dependencies in `requirements-usb650.txt` in the intended environment, or use the existing matching local LightKeeper dependencies. Set `LIGHTNINGKEEPER_USB_DEPS` if they are in a separate folder. The adapter reads the complete 4,097-byte spectrum and verifies the sync byte. It decodes 2,048 native 12-bit values, keeps the EEPROM wavelength axis, and applies zero smoothing or detector corrections. Exposure commands use whole milliseconds between 3 and 60,000 ms. The saved exposure is the commanded value. The USB650 lacks independent exposure readback through this adapter.
- The default acquisition interval is a device integration of 50 ms with back-to-back reads. Software overhead, USB transfer, driver buffering or retries can affect elapsed cadence. The status display reports measured return rate and local queue drops. Driver resets and queue losses introduce gaps in the sequence index. A long return interval alone cannot determine how many physical exposures were missed.

For a previously characterized detector the program checks the model/backend, exact factory-axis fingerprint, example identity, source-shard hash, calibrated axis and pixel mask. A matching Maya loads the archived Hg/Ar axis and 26-pixel mask. A matching USB650 uses the EEPROM axis and 142-pixel mask. The original factory axis is saved as `wavelength_nm_device.npy` in the run directory. Active wavelength and mask arrays are stored in the spectral HDF5 files. The `profile_status` metadata records fallback to the measured device axis when the archive is unavailable or belongs to a different detector. Use `--no-example-profile` to disable the automatic match or `--pixel-mask` for an additional boolean native-pixel mask. Temporal background subtraction occurs after these acquisition settings.

## Timestamp evidence

Each hardware frame includes host read-start and read-return monotonic times, the UTC wall-clock time immediately after the return, a sequence number and the nominal device integration. Windows uses QueryPerformanceCounter through Python's performance counter and GetSystemTimePreciseAsFileTime for UTC. The precision of the host timer does not characterize USB latency or synchronization between computers.

`clock_checks.jsonl` stores wall/monotonic samples. Supply `--ntp-server HOST` to log one SNTP check per minute in a separate thread. It records the estimated server-minus-host offset, network round-trip time and the time of the check. Neither the software nor the SNTP option changes the PC clock. Preserve external clock checks and audio sample-clock anchors when comparing optical arrivals to thunder. Manual clock offsets use the sign convention “UTC reference minus this station clock.”

## Command-line examples

Replace the placeholder serial and choose a new output folder on each computer. The GUI passes equivalent arguments. Starting a command with a real backend opens that instrument. The example replay uses recorded data offline.

```powershell
python -m lightningkeeper.acquire --backend maya --serial YOUR_MAYA_SERIAL --integration-ms 50 --spool --output D:\Storm\maya_01
python -m lightningkeeper.acquire --backend usb650 --serial YOUR_USB650_SERIAL --integration-ms 50 --spool --output D:\Storm\usb_01
python -m lightningkeeper.acquire --backend replay --replay-file examples\usb650_event50.npz --spool --output runs\example_usb_01
```

The `--settings` option accepts a JSON object of overrides for the documented detector settings. `--metadata` accepts location, optical geometry and observing notes as a JSON object. `--stop-file` selects a stop sentinel path. Ctrl+C or a GUI Stop request drains queued spectra, closes the session and releases the instrument. Up to three reconnect attempts handle a transient read failure. The new handle must match the original serial, wavelength axis and device settings. `transport.jsonl` logs each attempted recovery. An unrecoverable error is reported in `status.json` and the process exit code.

Live acquisition and detector/disk processing run separately with a bounded queue. If the disk cannot keep up and fills this queue, the status file counts rejected host frames and the spectral index retains sequence discontinuities. Replay can wait for disk and preserves each source frame. The `--spool` option saves all accepted native frames to temporary scratch storage for cross-station matching after the storm.

The acquisition tests exercise instrument selection with a fake OceanDirect API, USB650 sample decoding, failed-read gaps, simulated clocking, profile matching, and lossless replay of an archived USB burst. Earlier LightKeeper work establishes the device-specific API and packet conventions. Physical checkout of this application's new acquisition loop on each deployment computer is still required.

## Verifying paired spectra before retiring scratch storage

After bringing the two completed station directories together, supply the UTC reference minus host offset for A and B in milliseconds. Choose the timing tolerance in seconds using the clock records and exposure uncertainty. The examples below assume zero measured corrections and a one-second tolerance.

```powershell
python -m lightningkeeper.pair runs\maya runs\usb runs\paired.h5 --add-clock-offset-ms 0 0 --tolerance-s 1 --context-s 1
python -m lightningkeeper.pair runs\maya runs\usb runs\paired.h5 --verify-only
```

The first command selects the union of local pulses. Each station contributes all available scratch spectra around the selected intervals, including a partner that never crossed a trigger threshold. Each station group records the number of frames overlapping the nominal pulse, coverage warnings and whether the saved counts support a background estimate. A time gap, exposure change or clock step in the extracted frames keeps the cutout in raw counts. The warning also identifies missing pulse-interval coverage when neighboring context is present.

The paired quiet background uses usable local frames from the configured background interval ending before the first possible pulse onset after allowing for the specified clock tolerance. It retains the contributing frame indexes and spectra. Changing the amount of displayed context preserves this baseline. Each station's local event file also retains the baseline that triggered the recorder at that station.

By default the program reopens the newly written output and checks the raw data, frame index, masks, wavelength axis, quiet controls, median and signed subtraction against the two source runs. It sets `complete` and `source_verified` after readback passes. `--verify-only` repeats the check on an existing file using its recorded timing parameters. Inspect any `warnings_json` entries before retiring scratch. A verified cutout can document missing pulse coverage or insufficient quiet background. Retain the permanent session and event files with the paired product.
