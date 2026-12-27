# WP5.8: satellite, aerosols, eclipses

Built by Claude on 2026-11-16 in the worktree `wp5.8`, at Renaud's request ("work on WP5.8").
The sub-package is defined in `docs/work-packages/WP5-datasets.md` (four rows). The measurements
behind each choice are in the docstring of each `fetch.py`; the published figures in
`qa/published_figures_<id>.md` and the research notes in `qa/published_figures_wp58_sources.md`.

## What was built

Four datasets. Every definition is a draft by Claude (WP7). Backfilled on the Mac, in the
worktree's `data_nosync/`; not yet on the server (after WP1).

| dataset | tables | rows (backfill on the Mac) | revisions, refresh | checks |
|---|---|---|---|---|
| `meteoswiss_satellite` | `satellite_at_stations`, `satellite_by_block` (hourly sis, sisdif, cfc); `relative_sunshine_at_stations`, `relative_sunshine_by_block` (daily SrelD) | SATELLITE_ROWS, 2004 to 2026-11-15 | `overwrite`, daily, lookback 60 days | none found |
| `aeronet` | `aod`, `sda` (every point, levels 1.5 and 2.0) | 530,498 + 525,120, 2001-07 to 2026-11-15 | `append-only`, daily, lookback 800 days | 13 (AERONET's daily averages) |
| `ebas_aerosol` | `aod` (GAW-PFR, Davos and Jungfraujoch), `scattering`, `absorption` (Jungfraujoch in situ) | 1,022,364, 2004 to 2026-11-16 | `overwrite`, daily, lookback 550 days | 20 (Laj et al. 2020) |
| `solar_eclipses` | `local_circumstances` (no time column) | 38: 19 eclipses of 2001-2040 at Bern and Zurich | `overwrite`, every 30 days | 18 (published local circumstances) |

Each descriptor validates; a second fetch of the same window stores nothing (backfill again of
September 2026 for the satellite; a scheduled run for AERONET and EBAS: 0 new or changed). A
scheduled run takes 55 s (satellite, 60 days), 93 s (AERONET, 800 days) and 71 s (EBAS, 550
days) on the Mac. 13 tests on synthetic inputs (`server/tests/test_wp58_fetch.py`); the server's
499 tests pass.

## What Claude chose

1. **One dataset per source** (open question 5 of the WP5 doc): the three EBAS series in one
   dataset, the two AERONET products in one, and the satellite products together with SrelD
   (another MeteoSwiss collection, the same stations and blocks, the same refresh).
2. **The satellite extract** (the full grid is out, SPEC.md): the cell of each station of
   MeteoSwiss's current SwissMetNet list (158, all inside the grid; nearest cell by rounding the
   index), and blocks of 0.25 degree that are exactly 12 x 12 cells of the grid, over the whole
   box of the grid (180 blocks, also over France, Germany, Italy and Austria). The swissgrid
   project's blocks were those that hold a station: they change with the station list. A block
   mean is null when one of its cells has no value. For SrelD (1 km, Swiss coordinates, values
   only over Switzerland) the blocks average the Swiss cells whose centre lies in the block, with
   their count in `n_cells`.
3. **Three hourly products in one row** (sis, sisdif, cfc; also in the daily files and the
   archive from 2004), and a day gets rows only when the files of all three were read for it:
   with `overwrite`, a row written while a file was missing would replace a complete row. An hour
   that one file lacks leaves that value empty. (The first backfill required all three per hour;
   that dropped sis in 753 hours of 2015 and about 100 of 2021. Fixed, and backfilled again at
   Renaud's request.) Not taken: clear-sky SIS (siscf), direct (sisdir), albedo and the other 20
   products of the collection.
4. **Which satellite file:** the most final one that holds the day: the archive (month for the
   satellite, year for SrelD), else the month's `-last` file (SrelD), else the day's file. A
   lookback of 60 days: a day without its daily file (2 of 60 days in Sep-Nov 2026) comes only with
   the month's archive, up to 57 days later, and SrelD is revised in the month's file as late. The
   price: about 60 small files and 2 to 5 files of 72 MB per daily run. `expected_spacing` is not
   declared, because these holes are normal for up to 8 weeks.
5. **Satellite backfill from 2004**, the start of the archive (Renaud's answer, about 62 GB
   downloaded, by calendar year so that each SrelD year file is downloaded once).
6. **Missing values:** in the satellite and SrelD files, a value that is not finite or outside
   0-1500 W/m2 (sis, sisdif) or 0-100 % (cfc, srel) is null.
7. **AERONET:** the whole history of each site (Davos from 2001-07, Laegeren from 2003-08; the
   swissgrid project began in 2015); one row per site, level and instant; a fixed set of columns
   (8 wavelengths, the Angstrom exponents, water vapour, sun angle, air mass, instrument; for SDA
   the fine and coarse mode with their errors); `Last_Date_Processed` left out (it changes at each
   reprocessing). `fetch.py` fails on an AOD at another wavelength, another level or site, or a
   lunar SDA point. `append-only`: level 1.5 is revised for its last one or two days, and a
   backtest needs what was known at the time. Lookback 800 days: level 2.0 comes 13 to 20 months
   after the measurement.
8. **EBAS:** long tables by wavelength (the channels differ between files and instruments:
   AE33 520 nm at level 2 and 525 nm at level 1.5, NE300 450/525/635 nm); the PFR keyed on its
   nominal wavelength with the exact one in a column; a `resolution` per row for the 59-minute
   bins of the older PFR files; level in the key of the in-situ tables; `sahara_dust_flag` for
   flag 410. The files are chosen by patterns in the catalog at each fetch and read through
   OPeNDAP, only the window's hours; where files of one instrument and level overlap, the latest
   revision wins. Scope: the PFR at level 2; the TSI 3563 from 2010, the NE300 and the AE33 at
   levels 2 and 1.5. Left out: the TSI file of 2001-2012 (another layout), the AE31, MAAP, Aurora
   3000, the PFR files without level 2. `overwrite`, lookback 550 days (level 2 of a year comes in
   the middle of the next one).
9. **Eclipses computed by `fetch.py` from NASA's pages** (decade catalogues and Besselian
   elements), not typed in: SPEC.md excludes data delivered by hand. 2001-2040, Bern and Zurich, a
   row only where the penumbra reaches the place with the sun above the horizon. The search runs
   over t0 +- 3.5 h, and the note says when a contact needed the polynomials beyond the 6 hours of
   NASA's fit (Bern 2005-10-03: 8 minutes).
10. **Checks:** AERONET's own daily averages (computed by the source from the same points) for
    AERONET; Laj et al. 2020 for the Jungfraujoch scattering; the local circumstances published
    by Espenak, the Goetheanum and others (collected by the swissgrid project) for the eclipses.
    None for the satellite grids.
11. **The satellite time axis decoded by `fetch.py`** ("hours since <day>" or "days since <day>"),
    not by netCDF4's `num2date`: it fails on other units, and the tests run without netCDF4.
12. **A broken source file is read as missing.** A satellite or SrelD file whose time steps are
    not distinct steps of the span in its name, in order, is skipped with a message, and its days
    come from the next best file (the day's file, while it exists). The fetch does not fail: one
    broken monthly file would otherwise stop every backfill window that holds it. The price is a
    hole without an alert (May 2026, a warning in the descriptor).

## Findings

- **The satellite hourly stamp is the start of the hour.** The files have no time bounds.
  Against station GHI per 10 minutes (8 stations, September 2026) [T, T+1h) gives RMSE 53 W/m2,
  the next window 75; against hourly station GHI, lag 0 is best in every year 2019-2026 (89-96
  W/m2 against 135-166).
- **The satellite daily files equal the monthly archive** (14 days, three products, every
  row). **SrelD is revised once**, from the day's file to the month's file (absolute change:
  median 0.04, 90th percentile 0.55, maximum 8.33 percentage points at station cells); the year's
  file equals the month's file.
- **MeteoSwiss's archive files of sisdif and cfc for May 2026 are broken:** 720 of their 744
  time values are missing, and the slices are ordered by hour of the day, then day (the "daily"
  means draw one diurnal cycle over the month). The daily files of May are gone (kept about 58
  days), so May 2026 has no hourly row. The sis file of May is whole. Worth telling MeteoSwiss.
- **The archive lacks hours:** from 8,577 (2004) to 8,783 hours a year where all three products
  exist; 2015 lacks 753 hours of sisdif or cfc where sis exists.
- **The swissgrid project's satellite extract holds inf** in 1,734 rows of 58 hours (2015-2024):
  missing cells that its reader did not mask. Otherwise every value that both extracts hold is
  equal (2015 to 2026-09, 84 blocks and 158 stations in common; largest difference 0.0011, its
  float32 block means); its one station more is not in MeteoSwiss's list today.
- **AERONET's daily average is the plain mean of the points of the UTC day** (77 days at three
  sites, N equal on every day), also for days with 1 to 3 points. Over 15 days no point was
  removed; level 1.5 changed for the last one or two days before the older answer.
- **Laegeren has level 2.0 up to 2014-10-24**; the swissgrid project, which asked from 2015, found
  none and wrote that the service has none.
- **EBAS:** the near-real-time files are renamed every few hours; a new nephelometer (NE300) has
  level 1.5 data from 2026-10-19; the TSI's level 2 has no hour in 2011 and 2012; Laj et al.'s
  "DJF" for 2017 is January, February and December 2017 (only that gives their 91 %). adele's
  tables hold every hour and value of the swissgrid project's EBAS tables.
- **Eclipses:** 19 eclipses of 2001-2040 reach Bern and Zurich with the sun up; six of them are
  partly below the horizon (2003, 2011, 2026, 2028, 2036, 2039). The research agent's AERONET
  figures read through WebFetch held errors (an AOD read as -999, two readings of one Angstrom
  exponent): the checks take their values from the raw answers.

## Open

1. Renaud: the definitions (all drafts) and the choices 2, 3, 4, 7, 8 and 12. Perhaps tell
   MeteoSwiss about its broken files of May 2026 (sisdif, cfc).
2. Checks for `meteoswiss_satellite`: no published figure found
   (`qa/published_figures_meteoswiss_satellite.md`).
3. Backfill on the server after WP1 (the satellite: about 62 GB to download); then
   `review-dataset` before publishing.
4. Eclipses before 2015 and after 2027 have no check; Espenak's EclipseWise tables cover them.
