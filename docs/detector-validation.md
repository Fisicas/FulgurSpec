# Event retention and replay validation

At the default settings an event starts on any of three criteria. A positive O I 777.417 nm feature must reach eight local robust-noise units, two supported line features must each reach five, or two of three broadband medians must each reach eight against both the quiet level and the four most recent reads. The tested line list comprises O I 777.417, O I 844.636, the 821.75 nm complex, N I 868.25, N I 746.831, Hα 656.281 and candidate N II features at 500.515 and 567.956 nm. The broadband windows cover 420–510, 530–640 and 660–740 nm. These are retention criteria for optical candidates.

Each line height is the coefficient of a fixed 1.8 nm FWHM Gaussian in a fit with a linear continuum over ±5 nm. The feature must also have at least two unmasked near-center native pixels exhibiting positive excess above 20% of the fitted height. Temporal scores subtract the recent accepted median feature and divide by 1.4826 times the median absolute deviation with count floors of 1.0 for line heights and 0.6 for broad bands. Broadband triggers resist gradual illumination changes through the extra four-read comparison. Both axes and masks stay native to the instrument.

## What is saved

The detector needs twelve accepted frames in a two-second quiet window before arming. Each triggered event keeps its native spectra with a 0.75 s pre-roll and a 1 s post-roll after the last triggering frame. The background is a per-pixel median computed **before** the first trigger and held constant for the entire event. Its source spectra, sequence numbers and timestamps accompany the raw and signed excess spectra. The pulse index separates above-threshold islands and adjacent maxima with a sampled valley below half the weaker peak. Features inside a single exposure remain integrated. Close spacing may join two physical flashes into a single event file.

Quiet post-roll spectra compatible with the old baseline can seed the background for the next event as soon as the first ends. Elapsed-time gaps, a missing sequence number, a change in exposure, or a wall-clock step exceeding 100 ms reset the learned background. After five seconds of continuously active recording, the detector checks every 0.5 s for an approximately two-second interval with stable feature amplitudes. Each feature's range must fit within eight robust noise units; the permitted recent scatter is capped at twice the original quiet scatter. It saves the transition and closes a stable event with reason `sustained_steady_level` before rearming on the new measured level. Consecutive clipped frames can close as `sustained_clipping`, followed by warmup with unsaturated scans. A sufficiently steady, long-lived source can meet the same rule. The optional full-frame pairing spool preserves the complete record for later review. Variable, sustained events continue to stream to disk.

Memory use is bounded by the configured history size and frame-write buffers. HDF5 event spectra flush at least once per second of incoming data or every 128 incoming frames. At closure the pulse index scans the event's frame metadata in chunks of 4,096. The session records per-frame timing and decisions, along with one accepted quiet checkpoint every 60 s by default. Set `quiet_checkpoint_s` to 0 to disable sparse quiet spectra. A clean stop flushes final spectra before renaming the event file. An interrupted write can leave a `.partial` file.

## December 4 field replay

The deployed profiles were applied to every native frame in the five 60-second scheduled LightKeeper bursts that contain the seven previously identified Maya event representatives. These are burst IDs 16, 17, 22, 24 and 25, in the 10:00, 11:00 and 12:00 EST hourly files. A known window counted as recovered if any independently triggered frame fell within ±0.8 s of its Maya reference UTC. Raw UTC returns supplied the replay cadence. Tied timestamps retained file row order, with a 1 ns separation in the synthetic monotonic clock. HDF5 source files were opened for reading.

| Device | Native frames | Trigger frames | Event files | Known Maya windows recovered | Trigger frames outside those seven windows |
| --- | ---: | ---: | ---: | --- | ---: |
| Maya2000Pro | 6,000 | 29 | 10 | 7/7 (4, 5, 20, 21, 22, 50, 55) | 7 |
| USB650 | 5,860 | 4 | 3 | 3/7 (4, 5, 50) | 0 |

The seven extra Maya trigger frames have not been independently classified. The known windows were selected using the Maya record, and the sample comes from one daylight storm. These counts describe detection performance on this sample. They do not give a nighttime detection efficiency or a weather-independent false-alarm rate. The two small example archives distributed with the application contain event 50, with one event recovered in each excerpt.

The midnight covered-detector records provided separate electronic-background controls. For **each** instrument, the 10, 20 and 50 ms integrations yielded 3,000, 1,500 and 600 frames. With a fresh twelve-frame warmup for each integration, the detector was armed on 5,064 of the 5,100 frames. Both instruments produced zero triggers in those controls. This test samples detector noise under cover. Sources in the nighttime environment, including artificial illumination and moving objects, were absent.

To reproduce the full replay from the repository root, supply the December 4 analysis directory and the two completed instrument run directories. The analysis directory must contain the original per-frame Maya catalog and paired USB frame indices beneath `dual_storm_v01`. The script prints JSON records and uses a temporary directory for generated HDF5 artifacts.

```powershell
python -m tools.check_archived_bursts --analysis "$analysis" --maya-run "$mayaRun" --usb-run "$usbRun"
python -m unittest discover -s tests -p test_recorder.py
```

The test suite also exercises background reconstruction, two peaks separated by a deep valley, separated pulses within one archive, a gradual sky ramp, an isolated bad pixel, clipping, UTC jumps, exposure changes, and a new flash after a sustained illumination change.
