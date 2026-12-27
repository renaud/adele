# Published figures against meteoswiss_satellite

Written 2026-11-16 by Claude (WP5.8). No check yet: no published figure of these grids was found.

A research agent searched on 2026-11-16 (`qa/published_figures_wp58_sources.md`, section 1): no
MeteoSwiss document found states a value of the satellite grid (SIS, SISDIF, CFC) or of SrelD at
a named place and period. The climate bulletins quote stations; the pages on the satellite
climatology are rendered by JavaScript; figures of older HelioMont versions (Stöckli 2013,
Castelli et al. 2014) can't be reproduced with v4.2.0. The Product User Manual of v4.2.0 (Table 5)
gives mean SIS per elevation band (147.3, 146.9 and 161.2 W/m2, from 27, 27 and 19 stations)
without the stations, the period, or whether the means are of the satellite or of the stations.

Two traps from the manuals, for anyone who compares with MeteoSwiss's own daily, monthly or
yearly files: the daily SIS of MeteoSwiss is not the mean of the hourly values, and a mean of
SrelD does not give SrelM or SrelY.

What was compared instead (not a published figure; measured 2026-11-16, `fetch.py` docstring):

- The time stamps: SIS against the station GHI per 10 minutes and per hour of the swissgrid
  project (2019-2026), lag 0 best in every year.
- The daily files against the monthly archive (14 days, all three products): equal.
- adele's extract against the swissgrid project's extract of SIS (2015 to 2026-09, built with
  xarray from the same archive files): every value that both hold is equal (largest difference
  0.0011, its float32 block means; 84 blocks and 158 stations in common); its 1,734 inf values
  are null in adele. Script: `scratch_nosync/tools/sat_vs_sgp.py` in the worktree (not kept).

Possible checks later: MeteoSwiss's gridded climate normals 2004-2020 of global radiation
(opendata.swiss, refused to WebFetch), or a value that MeteoSwiss publishes for a named event.
