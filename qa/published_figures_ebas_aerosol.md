# Published figures against ebas_aerosol

Written 2026-11-16 by Claude (WP5.8, `skills/add-dataset`, step 8). Figures found by a research
agent (`qa/published_figures_wp58_sources.md`, section 3), computed on adele's backfill of
2026-11-16 (2004 to 2026-11-16, worktree wp5.8) by `qa/tools/published_check_ebas.py
<data_dir>`. The 20 checks of `datasets/ebas_aerosol/checks.yaml` pass.

## Laj et al. 2020: Jungfraujoch scattering of 2017

Laj et al., AMT 13, 4353-4392, 2020, supplement Table S2, row "JFJ TSI 3563" (hourly data from
EBAS, 550 nm, 273.15 K and 1013.25 hPa, samples at RH <= 50 %). adele: level 2 of the TSI 3563 at
550 nm, UTC. Published value in brackets.

| period | availability | median | 10th percentile | 90th percentile |
|---|---|---|---|---|
| 2017 | 93.0 % (93) | 0.90789 (0.91) | 0.14479 (0.14) | 8.72630 (8.73) |
| DJF: Jan, Feb, Dec 2017 | 91.0 % (91) | 0.38818 (0.39) | 0.08749 (0.09) | 1.89702 (1.9) |
| DJF: Dec 2016 to Feb 2017 | 98.9 % (91) | 0.37714 (0.39) | 0.10176 (0.09) | 1.81007 (1.9) |
| MAM 2017 | 82.4 % (82) | 1.30105 (1.3) | 0.21226 (0.21) | 8.56917 (8.57) |
| JJA 2017 | 99.9 % (100) | 4.19003 (4.2) | 0.43933 (0.44) | 13.15076 (13.15) |
| SON 2017 | 98.6 % (99) | 0.54485 (0.54) | 0.12204 (0.12) | 3.50008 (3.5) |

- All 20 values match within their rounding with DJF = January, February and December 2017;
  December 2016 to February 2017 gives 98.9 % availability and a median of 0.38, so the paper's DJF
  is the months of 2017. The paper doesn't say so.
- adele has no relative humidity of the sample, so the RH filter can't be applied; the match
  says that it removed nothing in level 2 of 2017 (or that level 2 is already filtered).
- Percentiles with DuckDB's `quantile_cont` (linear interpolation); the paper doesn't name its
  method, and the values match at two decimals.
- Two values sit within 0.005 of the edge (the year's 10th percentile 0.14479, SON median
  0.54485): a later revision of the 2017 file by EBAS could move them out of the tolerance.

## Also compared: the swissgrid project's tables

Not published figures, but built from the same files on 2026-10-31/11-01 with another reader
(OPeNDAP binary subsets decoded by hand, netCDF files): every hour and value is in adele (AOD at
500 nm 19,141 hours, scattering at 550 nm 90,179, absorption at 520/525 and 880 nm 79,654 each;
largest difference 3e-5, that project stored float32). Script: `scratch_nosync/tools/ebas_vs_sgp.py`
in the worktree (not kept).

## Left out

- Collaud Coen et al. 2026 (ACP 26, 1623), dust hours at Jungfraujoch per year: computed with the
  optical method (negative SSA Angstrom exponent over 4 h or more), not with flag 410; the flag
  is set in no hour of 2019 and 2020, the paper counts 625 to 914 hours in 2020.
- Laj et al. 2020, absorption at Jungfraujoch: from the MAAP, not the AE33.
- MeteoSwiss's list of the latest dust events (September and October 2026): a moving window of a
  JavaScript page, no time zone; level 1.5 of 2026 carries no flag 410.
- Masoom et al. 2026, wildfire smoke of 30 September to 1 October 2023 at Jungfraujoch: maximum
  scattering 366 and absorption 19 1/Mm "at 550 nm", time resolution not stated (the PDF was too
  large to read in full).
- No published mean of the GAW-PFR AOD at Davos or Jungfraujoch inside 2014-2025 was found.
