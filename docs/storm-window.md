# FulgurSpec · Storm Window

![Spectral horizon badge with a single measured line beneath the lightning channel](images/storm-window-v03/a-spectral-horizon-176.png)

In **Spectral horizon**, the illustrated channel meets the measured O I peak near 777 nm. A thin, unfilled line joins the 563 valid native detector samples from 650 to 900 nm in wavelength order. The path breaks at five masked pixels. The SVG preserves each measured vertex when enlarged. [Scalable badge](images/storm-window-v03/a-spectral-horizon.svg) · [1024 px PNG](images/storm-window-v03/a-spectral-horizon.png) · [Windows ICO](images/storm-window-v03/a-spectral-horizon.ico) · [Social preview](images/fulgurspec-storm-window-social-v04.png)

The 1,120 constituent scans form 56 background-subtracted event means from the horizontal Maya2000Pro view. The badge scales their mean linearly to fit the window. The social preview enlarges 710–895 nm in detector counts and labels five atomic features. Both drawings retain the unsmoothed composite. [Numerical data](../examples/maya_storm_composite_1s_v01.npz) · [Event selection, calibration and subtraction](../examples/storm-composite-v01.md)

## Earlier icon studies

[Side-by-side comparison](images/storm-window-v02/storm-window-directions-v02.png)

| Icon study | Reading the spectrum | Artwork |
| --- | --- | --- |
| **A · Spectral horizon** | Wavelength increases left to right. Linear height preserves the relative peak amplitudes. The drawn channel meets the O I complex near 777 nm. | [PNG](images/storm-window-v02/a-spectral-horizon.png) · [Windows ICO](images/storm-window-v02/a-spectral-horizon.ico) |
| **B · Emission band** | Each column displays the strongest valid detector sample within its wavelength interval. Brightness follows an inverse hyperbolic sine stretch, asinh(8 × relative excess) / asinh(8), with negative values displayed at zero. Amber is a display color. | [PNG](images/storm-window-v02/b-emission-band.png) · [Windows ICO](images/storm-window-v02/b-emission-band.ico) |
| **C · Spectral rim** | Wavelength increases at a constant angular rate around the lower arc, from left to right. Linear inward distance from the arc represents peak height. | [PNG](images/storm-window-v02/c-spectral-rim.png) · [Windows ICO](images/storm-window-v02/c-spectral-rim.ico) |

## Reproduction

Rebuild the designs from the bundled spectrum and storm illustration with these commands from the repository root. Choose a fresh output location.

```powershell
python -B -X utf8 tools/render_storm_icons.py .\storm-art --horizon-only
python -B -X utf8 tools/render_storm_window_preview.py --mark .\storm-art\a-spectral-horizon-176.png --output .\storm-art\social-preview.png
```
