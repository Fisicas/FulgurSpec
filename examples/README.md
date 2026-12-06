# Recorded flash for replay

These two excerpts contain native LightKeeper scans of event 50 on December 4, 2026. The common crop runs from 5.5 seconds before to 3.5 seconds after the Maya reference frame at 17:22:52.189 UTC. Every saved scan in that interval is included. Both detectors integrated for 50 ms. The Maya recorded 180 frames with 2,068 pixels from a horizontal forest view through a screen and 600 µm fiber. The USB650 recorded 176 frames with 2,048 pixels from an 87° cloud view through an open window with an 800 µm probe. The data were recorded by Michael Raymond Nelson. The public example omits station coordinates, computer paths and physical device serials.

The `counts` arrays retain the archived single-scan readings, including the original instrument corrections. They have no additional smoothing, temporal averaging or background subtraction. Wavelength increases in original pixel order. `wavelength_nm_device` preserves the device axis. `wavelength_nm` uses the same-serial November 1 Hg/Ar fit for Maya and the device solution for USB. `valid_mask` excludes the original flagged hot and cold pixels from the detector statistics. `utc_ns` holds host read-return timestamps. The archive did not save monotonic timestamps. Wall-clock differences used for replay timing cannot reconstruct missing hardware timing information. Each file embeds its source shard SHA-256 and inclusive zero-based row indices.

The two records come from a previously selected bright daytime event. They exercise the complete program with a measured pulse and real backgrounds. They provide no estimate of nighttime sensitivity, false-positive rate or calibration.

[Export script](../tools/export_example.py)

The current Storm Window artwork uses the equal-weight composite from the completed December 4 Maya record. [Storm composite and acquisition provenance](storm-composite-v01.md)

## One-second spectrum on the social preview

The earlier single-flash FulgurSpec preview uses historical Maya event 10, centered at **16:18:12.787 UTC on December 4, 2026**. It is the strongest one-second Maya average in the December 4 catalog by 777 nm excess. It came from the horizontal forest view through the 600 µm fiber and screen. LightKeeper averaged **20 scans at 50 ms each** in the block. The recorded start and end are 0.999984 s apart. The archive reports zero saturated scans. [Single-flash preview](../docs/images/fulgurspec-social-preview-1s-v01.png) · [Numerical spectrum](maya_event10_1s.npz)

The plotted ordinate is the archived block mean minus the per-pixel median of **36 nearby quiet block means**, in detector counts per scan. Eighteen controls precede and eighteen follow the event. Their midpoints are 3.00–20.00 s from its midpoint. This reproduces the historical offline extraction. The live flash trigger uses preceding quiet frames. The horizontal axis is the November 1 Hg/Ar air-wavelength solution in increasing native pixel order. The plot shows 640–900 nm of the saved spectrum with gaps at flagged pixels. It applies no smoothing, resampling, continuum fit, amplitude normalization or radiometric correction. Text identifies the hydrogen, neutral nitrogen and neutral oxygen features.

In the 670–705 nm interval the neighboring-pixel scatter is **3.47 counts/scan** for this curve and **11.31 counts/scan** for the earlier event-50 preview. The estimate is 1.4826 times the median absolute deviation of adjacent-channel differences, divided by √2, using the 75 valid pairs in each trace. This describes the appearance of two different flashes with different sky backgrounds. It cannot isolate the effect of exposure averaging.

The archive contains the complete 2,068-pixel block mean, control median, signed excess, both wavelength axes, the original bad-pixel mask, control row IDs and host timestamps. Its metadata identifies the closed hourly file, zero-based row 1092, and SHA-256 digests for the closed file, earlier catalog snapshot and calibration. Those two hourly file hashes differ. The export checks the row timestamps and reproduces the earlier signal, control and difference spectra on every channel within their CSV rounding precision. The data were recorded by Michael Raymond Nelson.

Render a new PNG in a fresh location from the repository root with the following command. To re-export from the original one-second archive, use the script's `export` subcommand with the completed LightKeeper run directory, the Maya event catalog directory and the wavelength calibration JSON. Both commands create new output files. [Export and render script](../tools/make_fulgurspec_preview.py)

```powershell
python -B -X utf8 tools/make_fulgurspec_preview.py render --output preview-local.png
```
