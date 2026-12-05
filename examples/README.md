# Recorded flash for replay

These two excerpts contain native LightKeeper scans of event 50 on December 4, 2026. The common crop runs from 5.5 seconds before to 3.5 seconds after the Maya reference frame at 17:22:52.189 UTC. Every saved scan in that interval is included. Both detectors integrated for 50 ms. The Maya recorded 180 frames with 2,068 pixels from a horizontal forest view through a screen and 600 µm fiber. The USB650 recorded 176 frames with 2,048 pixels from an 87° cloud view through an open window with an 800 µm probe. The data were recorded by Michael Raymond Nelson. The public example omits station coordinates, computer paths and physical device serials.

The `counts` arrays retain the archived single-scan readings, including the original instrument corrections. They have no additional smoothing, temporal averaging or background subtraction. Wavelength increases in original pixel order. `wavelength_nm_device` preserves the device axis. `wavelength_nm` uses the same-serial November 1 Hg/Ar fit for Maya and the device solution for USB. `valid_mask` excludes the original flagged hot and cold pixels from the detector statistics. `utc_ns` holds host read-return timestamps. The archive did not save monotonic timestamps. Wall-clock differences used for replay timing cannot reconstruct missing hardware timing information. Each file embeds its source shard SHA-256 and inclusive zero-based row indices.

The two records come from a previously selected bright daytime event. They exercise the complete program with a measured pulse and real backgrounds. They provide no estimate of nighttime sensitivity, false-positive rate or calibration.

[Export script](../tools/export_example.py)
