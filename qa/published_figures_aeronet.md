# Published figures against aeronet

Written 2026-11-16 by Claude (WP5.8, `skills/add-dataset`, step 8). The figures were found by a
research agent (`qa/published_figures_wp58_sources.md`, section 2); the raw answers were then
downloaded and compared with adele's points by `qa/tools/published_check_aeronet.py <data_dir>
<raw_dir>`, on the backfill of 2026-11-16 (2001-07 to 2026-11-15, worktree wp5.8). The 13 checks
of `datasets/aeronet/checks.yaml` pass (`adele-server check aeronet`).

## AERONET's daily averages are the means of our points

The web service gives daily averages with `AVG=20` (help page
https://aeronet.gsfc.nasa.gov/print_web_data_help_v3_new.html; it does not say how they are
computed). Compared with adele's points of the same site and level, per UTC day:

| site | product | days | columns | largest difference | N |
|---|---|---|---|---|---|
| Davos | AOD20, March 2022 | 24 | aod_500, aod_870, ae_440_870 | 5.3e-7 | equal on every day |
| Davos | AOD15, 13-16 March 2022 | 3 | same | 5.3e-7 | equal |
| Davos | SDA20, 14-17 March 2022 | 2 | total, fine, coarse AOD at 500 nm | 4.3e-7 | equal |
| Davos | AOD20, 4-9 February 2021 | 4 | as AOD | 4.5e-7 | equal |
| Davos | AOD20, 29 Sep to 2 Oct 2023 | 4 | as AOD | 4.8e-7 | equal |
| Davos | AOD20, 6-9 April 2024 | 3 | as AOD | 5.0e-7 | equal |
| Davos | AOD20, June 2019 | 13 | as AOD | 5.6e-7 | equal |
| Payerne | AOD15, June 2025 | 9 | as AOD | 5.0e-7 | equal |
| Laegeren | AOD15, 1-11 July 2023 | 11 | as AOD | 6.7e-7 | equal |

So a daily average is the plain mean of the points of the UTC day, and N is the number of points
with a value; days with 1 to 3 points get an average too (the V2 rule "more than three
observations" doesn't hold in V3). The differences come from the rounding: AERONET averages its
unrounded values, adele the six decimals of the answer. Hence the tolerance of 0.000001.

The service also returns a day more on each side of the requested days (filtered on the date).

## Corrections to the research notes

- Davos, 2024-04-08 and 09: the agent read AOD at 500 nm as -999 through WebFetch; the raw answer
  gives 0.391725 and 0.588517 (and AOD 870 nm 0.355963 and 0.547031, as the agent read). The
  Angstrom exponent of 2024-04-08 is 0.158215 (the agent had two readings, 0.060175 and 0.158215).
- Laegeren, July 2023: the raw answer has AOD at 500 nm (the agent read -999).

## Left out

- Papers with AOD statistics at Davos (Masoom et al. 2026 for 2004-2022, Karanikolas et al. 2022
  for 2007-2019, the GAW-PFR report for 1999-2019): other periods, other instruments or a trend.
- AERONET's monthly averages: only as all-site archives
  (`https://aeronet.gsfc.nasa.gov/data_push/V3/AOD/AOD_Level20_Monthly_V3.tar.gz`), not downloaded;
  their averaging rule for V3 is not documented.
