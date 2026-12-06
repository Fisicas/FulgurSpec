# FulgurSpec · Storm Window

![Three Storm Window badges with the measured spectrum beneath a branching lightning channel](images/storm-window-v02/storm-window-directions-v02.png)

The cloud and lightning channel are an illustration. All three badges carry the same mean spectrum, from 650 to 900 nm in air. Each badge uses the horizontal Maya2000Pro view of the December 4 storm. The 1,120 constituent scans form 56 background-subtracted event means. [Numerical data](../examples/maya_storm_composite_1s_v01.npz) · [Event selection, calibration and subtraction](../examples/storm-composite-v01.md) · [Editable spectral trace](images/storm-window-v02/storm-mean-trace.svg)

| Icon study | Reading the spectrum | Artwork |
| --- | --- | --- |
| **A · Spectral horizon** | Wavelength increases left to right. Linear height preserves the relative peak amplitudes. The drawn channel meets the O I complex near 777 nm. | [PNG](images/storm-window-v02/a-spectral-horizon.png) · [Windows ICO](images/storm-window-v02/a-spectral-horizon.ico) |
| **B · Emission band** | Each column displays the strongest valid detector sample within its wavelength interval. Brightness follows an inverse hyperbolic sine stretch, asinh(8 × relative excess) / asinh(8), with negative values displayed at zero. Amber is a display color. | [PNG](images/storm-window-v02/b-emission-band.png) · [Windows ICO](images/storm-window-v02/b-emission-band.ico) |
| **C · Spectral rim** | Wavelength increases at a constant angular rate around the lower arc, from left to right. Linear inward distance from the arc represents peak height. | [PNG](images/storm-window-v02/c-spectral-rim.png) · [Windows ICO](images/storm-window-v02/c-spectral-rim.ico) |

Icon amplitudes share one display scale, set by the highest valid pixel of the composite in this interval. The native numerical mean retains signed detector counts per 50 ms scan. The banner enlarges 710–895 nm and labels five atomic line complexes. The icon candidates include dedicated drawings for 16–256 px to retain contrast on the desktop. [Social preview with Spectral horizon](images/fulgurspec-storm-window-social-v02.png)

Rebuild the designs from the bundled spectrum and storm illustration with these commands from the repository root. Choose a fresh output location.

```powershell
python -B -X utf8 tools/render_storm_icons.py .\storm-art
python -B -X utf8 tools/render_storm_window_preview.py --mark .\storm-art\a-spectral-horizon.png --output .\storm-art\social-preview.png
```
