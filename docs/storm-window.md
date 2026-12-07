# Spectral Horizon

![FulgurSpec's Spectral Horizon icon](images/storm-window-v03/a-spectral-horizon-176.png)

In **Spectral Horizon**, the FulgurSpec icon, the illustrated lightning channel meets the measured neutral oxygen peak near 777 nm. A thin, unfilled line joins all 563 valid detector samples from 650 to 900 nm in native wavelength order. The path breaks at five masked pixels. The SVG preserves each measured vertex when enlarged. [Scalable icon](images/storm-window-v03/a-spectral-horizon.svg) · [1024 px PNG](images/storm-window-v03/a-spectral-horizon.png) · [Windows ICO](images/storm-window-v03/a-spectral-horizon.ico) · [Earlier December 4 preview](images/fulgurspec-storm-window-social-v04.png)

The 1,120 constituent scans form 56 background-subtracted event means from the horizontal Maya2000Pro view. The badge scales their mean linearly to fit the window. The December 4 preview enlarges 710–895 nm in detector counts and labels five atomic features. Both drawings retain the unsmoothed composite. [Numerical data](../examples/maya_storm_composite_1s_v01.npz) · [Event selection, calibration and subtraction](../examples/storm-composite-v01.md)

## Reproduction

The [current social preview](images/fulgurspec-social-preview-v01.png) uses the [December 6 mean](../examples/maya-event-equal-mean-v01.md).

Rebuild the icon and December 4 preview from the bundled spectrum and storm illustration using a fresh output location.

```powershell
python -B -X utf8 tools/render_storm_icons.py .\storm-art --horizon-only
python -B -X utf8 tools/render_storm_window_preview.py --mark .\storm-art\a-spectral-horizon-176.png --output .\storm-art\social-preview.png
```
