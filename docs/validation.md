# Validation of the local development build

## Recorded storm spectra

The two December 4 event-50 excerpts are 50 ms measurements of the same flash. Each recorder independently recovered one event with the default settings. Maya saved 38 frames and USB650 saved 35 frames including context. The peak read returns differed by 46.55 ms. These are independent, unsynchronized readouts. The short offset alone does not measure a physical delay between the two views. The software can preserve all 176 native USB replay spectra and timestamps in scratch without queue losses.

As a separate regression test, the USB trigger thresholds were deliberately raised until no local USB event passed. Pairing still recovered the USB native spectra around the Maya pulse. The recovered samples, control median and signed differences were checked against the input archive. This is the use case for temporarily keeping all accepted scans on both stations.

The broader replay covered five complete archived burst sequences that contained seven known Maya event windows. With the default detector, Maya recovered 7/7 and USB independently recovered 3/7. Maya retained 10 candidate groups from 6,000 frames. Seven individual trigger frames fell outside the seven reference windows expanded by ±0.8 s; those extra frames are unclassified. USB retained three groups from 5,860 frames. The five sequences were chosen because they contained cataloged events. These numbers describe recovery on a selected daylight example. The covered dark controls produced zero trigger frames among 5,064 armed samples per instrument across three integration times. A covered detector excludes changing sky, lamps, reflections and weather, all of which can generate candidates in a field run.

[Detector criteria, full-burst reproduction and dark controls](detector-validation.md)

## Satellite association

Three adjacent GOES-19 GLM-L2-LCFA granules were tested against the event-50 Maya replay. At a 30 km radius, 18 quality-zero optical groups from one parent flash overlap the nominal pulse interval directly. A ±1 s window gives 107 groups from two parent IDs, matching the 107 group IDs found in the earlier independent analysis. One flash centroid meets the 30 km criterion. The granules and private station coordinates are external to the software archive. [NOAA granule containing the matches](https://noaa-goes19.s3.amazonaws.com/GLM-L2-LCFA/2026/338/17/OR_GLM-L2-LCFA_G19_s20263381722400_e20263381723000_c20263381723018.nc)

## Deployment boundary

The actual Windows desktop console was exercised with two simulation workers and with real data replay. The portable source includes a no-device software preflight, the same-serial reconnect logic, USB650 packet decoder checks, numerical background checks, multi-pulse tests and tests of audio anchor interpolation and ambiguous matches. The new app still requires a physical short recording on each deployment computer after LightKeeper releases that serial. Nighttime backgrounds, absolute throughput, hour-scale clock agreement, actual dead time and unattended reliability on both computers remain to be measured.

[Station checkout](field-guide.md) · [Example data and original units](../examples/README.md)
