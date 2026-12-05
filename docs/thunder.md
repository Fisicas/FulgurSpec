# Timing thunder against optical spectra

This offline tool takes a finalized, uncompressed PCM WAV from a separate microphone recorder, UTC time references actually observed in that recording, and manually picked thunder onsets. It writes a CSV of possible optical–acoustic associations. Use the original continuous WAV. Trimming, resampling, interruptions, recorder pauses and clock resets change the mapping between samples and UTC. Process separate continuous segments with their own time references.

## Collect clock anchors and pick arrivals

Record a timing signal with a known UTC time in the audio stream if available. Two or more such anchors, ideally bracketing the storm, allow a sample-rate estimate. An audible reference generated or observed against a synchronized clock is usable if its trigger, playback and acoustic delays are known or included in its uncertainty. A recorder start-button time has uncertainty from startup latency. The precision displayed on a recorder or computer clock alone does not establish an anchor error.

Create `anchors.csv` with one row per time reference. The following numbers illustrate the format. Substitute actual times, zero-based sample-frame indices and uncertainty bounds. At 48 kHz a stereo sample frame contains the simultaneous left and right samples.

```csv
sample,utc,uncertainty_ms
48000,2026-12-06T00:00:01.000000Z,5
172848010,2026-12-06T01:00:01.000000Z,5
```

The tool accepts either a timezone-qualified ISO timestamp (`utc`, microsecond precision) or integer Unix nanoseconds (`utc_ns`). The uncertainty on each anchor should include acquisition latency and uncertainty in registering that time reference to the audio. WAV file creation and modification timestamps do not enter this calculation.

In an audio editor, pick the first identifiable arrival for each thunder event. Inspect the waveform and spectrogram around each onset to set a timing bound appropriate to local wind, rain and traffic. Record the pick in a separate `picks.csv`, retaining the unmodified audio. A rumble can contain arrivals from different portions of one channel.

```csv
sample,uncertainty_ms,label
528000,120,first audible onset
960000,450,faint onset in rain
```

## Run the comparison

The example below uses two run directories, additive station clock corrections of zero, illustrative optical time bounds of 100 and 150 ms, a 12–18 °C still-air interval and a 0–60 s delay search. Replace each assumption with the one appropriate to the observations. Each optical bound includes uncertainty from instrument readout and residual station clock offset. Use the device's clock samples, clock status and transport diagnostics to set it. One station argument is sufficient to run a single-instrument comparison.

```powershell
python -m lightningkeeper.thunder --wav storm.wav --anchors anchors.csv --picks picks.csv --station Maya .\maya_run 0 100 --station USB650 .\usb_run 0 150 --temperature-c 12 18 --delay 0 60 --drift-ppm 100 --output thunder_matches.csv
```

With a single anchor the tool uses the WAV header sampling rate. Between successive anchors it fits time linearly to those two samples. Outside the anchors it extrapolates the nearest segment. It adds a conservative linear combination of anchor error bounds, a residual rate-error allowance growing with time from the closest anchor, the manual onset error and half a sample of quantization. The default residual rate allowance is 100 ppm, a user-adjustable assumption. A recorder-specific bound is preferable, particularly for extrapolation. Discontinuities and unknown playback latency can exceed these modeled bounds.

## Interpret associations

For optical pulses, time support extends from the first triggering frame's return time minus its nominal exposure to the last triggering frame's return time. The selected station correction is **added** to the recorded UTC, then the support is expanded on each side by the supplied uncertainty. For each audio pick, the software subtracts this optical interval from the audio interval. Every result intersecting the chosen propagation-delay window appears, including cases where multiple optical records or multiple acoustic picks are compatible. Rows include the two candidate counts. Simultaneous pulses from two stations can describe the same discharge. The table also retains unmatched audio picks and optical pulses.

The distance range is the compatible, nonnegative delay interval multiplied by the chosen lower and upper sound speeds. The CSV preserves the delay interval before clipping to the search window and both sound-speed bounds. With temperature input, the dry still-air approximation is `c = sqrt(1.4 × 287.05 × (T_C + 273.15))` in m/s. To account for humidity, wind projection, refraction or other path knowledge, supply effective propagation speeds directly, e.g. `--sound-speed 335 350`. All bounds are conditional, without a probability or confidence level. The WAV basename and SHA-256, hashes of the anchor and pick tables, effective sampling rate, time bounds, station label and event/pulse indices accompany each row. Keep the command line and source tables with the CSV. [NASA speed of sound](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/speed-of-sound-interactive/)

An earliest audible arrival can estimate range to the nearest audible portion of the channel under the adopted propagation model. Other portions can produce later arrivals or echoes, and multiple discharges can contribute to a rumble. Neither range alone nor the diffuse fiber spectra establish a ground attachment point or intracloud versus cloud-to-ground classification. [NOAA thunder acoustics](https://www.weather.gov/safety/lightning-science-thunder)
