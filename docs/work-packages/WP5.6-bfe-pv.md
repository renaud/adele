# WP5.6: PV of BFE

Built by Claude on 2026-11-16 in the worktree `wp5.6`, at Renaud's request ("work on WP5.6, in a
worktree"). The sub-package is defined in `docs/work-packages/WP5-datasets.md` (four datasets,
"PV of BFE and SolarEdge"). SolarEdge was dropped by Renaud on 2026-11-16: the site has no API
key, and the dataset is not needed. The measurements behind each choice are in the docstrings of
the three `fetch.py`; the published figures in `qa/published_figures_bfe.md`.

## What was built

| dataset | tables | revisions, refresh | rows (backfill on the Mac) | checks |
|---|---|---|---|---|
| `bfe_production_plants` | `plants` (every plant of the register), `plant_details` (the parts of the PV plants); no time column (D22) | `overwrite`, raw answers kept (D33), every P1D | 339,499 + 406,676, the register of 2026-09-16 | 3 (SRF), pass |
| `bfe_pv_estimate` | `by_district`: PV estimate per district and hour | `overwrite`, every PT6H, lookback P7D | 425,568, 2026-07-12 to 2026-11-15 (the API's `totalRecords`); a second fetch changes nothing | none found |
| `bfe_pv_forecast` | `by_district`: PV forecast per run, district and hour | `none`, window on `issued_at`, every PT1H, lookback P1D | 1,355,354 in 372 runs, issued 2025-10-17 to 2026-11-16 (the API's `totalRecords`); a scheduled fetch with nothing new takes 11 s | none found |

All three descriptors validate. Tests on synthetic answers: `server/tests/test_bfe_fetch.py`
(13). Six examples, two per dataset, without `verified_at`. Every definition is a draft by
Claude. Not yet on the server.

## What Claude chose

1. **The whole register, not the PV plants only.** The inventory named it `pv_plants`; the zip
   holds 2,044 plants of other technologies (hydro 12.9 GW, nuclear 3.0 GW), which cost nothing.
   PV is `sub_category = 'photovoltaic'`. Id `bfe_production_plants`.
2. **The parts of the PV plants as a second table** (`plant_details`, from `PlantDetail.csv`,
   which swissgrid_project didn't parse): power, tilt and orientation per part.
3. **Open question 4 of WP5-datasets.md (retired plants):** a table without a time column can't be
   `append-only` (D32), so the table mirrors the register and loses a plant that leaves it. The
   raw answers keep each state of the zip (`adele.raw: keep`, 19 MB per state; an unchanged zip is
   not kept again): the plants that leave stay in the archive, not in a table.
4. **Codes from the catalogues:** `subcat_2` --> `photovoltaic`, `plantcat_4` -->
   `run_of_river`, and so on. Each id is checked against the English label of the catalogue in
   the zip, so a renumbered catalogue stops the fetch.
5. **lat and lon by swisstopo's approximate formulas** (no pyproj): within 2.3 m of
   swissgrid_project's pyproj values on all 337,455 PV plants.
6. **`suspect` on the parts:** `power_too_high` when a plant's parts sum to more than 100 times
   its `total_power_kw` (finding 3). The values are kept.
7. **Estimate and forecast as two datasets:** their revisions and windows differ.
8. **Estimate: `overwrite`.** No value changed in 15 days (finding 1). Every PT6H, lookback P7D.
9. **Forecast: window on `issued_at`, `revisions: none`**, as the WP5 doc planned ("like
   weathernext3"). A fetch first asks the next 6 hours (one answer): their rows belong to the
   newest run. If that run is older than the window, the fetch returns nothing; else it reads the
   target hours from 16 days before the window (the runs that filled a past stretch reach 15.3
   days back) to 6 days after it (a run reaches 4.7 days ahead), and keeps the runs issued in the
   window. Cost: one answer per hour, about 90 answers (5 minutes) when a new run is out.
   The server also asks the gaps between the stored runs of the lookback (two or three per
   hourly fetch). For a window that lies before the newest run, one answer for one district (one
   row per hour, up to 40 days in an answer) from 2 days before the window to its end tells
   whether a run of the window holds rows: every run holds every district with the same hours,
   and a run keeps the hours from its first target hour (at most 36 h before the next run) to the
   first one of the next run. Without it, a scheduled fetch that found nothing new took 9 minutes;
   with it, 11 s. Lookback P1D: a run published up to a day after its `issued_at` is still fetched
   (on 2026-11-16 the table's `updatedAt` was 14:40 UTC, for the run of 14:00:24).
10. **Forecast: checks of a whole run.** Every run must hold the districts of the first answer,
    with the same target hours in each (true for all 357 runs of the history); when the window
    holds the newest run, the first answer is asked again at the end, and a newer run fails the
    fetch (the next hourly fetch tries again). With `revisions: none`, a run stored in part would
    never be completed (TODOs.md, "Found on 2026-11-14").
11. **Forecast: no raw answers.** `adele-server import` works only for `append-only` datasets
    (D33), so the answers of a `none` dataset could not be parsed again; and a run stays in the
    API until the next one (about 24 h), time enough to fix a failing parse.
12. **Forecast: `delivery_start` = API stamp - 1 h**, `model_version` (v1: band, v2: quantiles)
    from the columns that the source fills, and `suspect = 'spike'` for a v1 row above 100 MWh
    (the 732 rows of 2025-11-04 .. 06).
13. **Units: MWh** (the source's kWh / 1000), one column, which is also the mean MW over the hour.
14. **Paging: windows of 6 hours for all districts, no `offset`** (finding 4).

## Findings

1. **The dashboard's estimate was not revised in 15 days.** The 367,224 rows of 2026-07-12 ..
   10-29 that swissgrid_project downloaded on 2026-11-01 are all there on 2026-11-16, with the
   same four values in whole kWh, and no other row.
2. **Three days have no estimate:** 2026-08-18, 2026-10-02 and 2026-10-20 (UTC), missing on both
   dates. swissgrid_project's README counted the hours but not the span (2,568 of 2,640).
3. **The register: 140 PV plants whose parts sum to more than 100 times their power** (216,000
   against 229.5 kW in Dietikon), 1,714 MW too many in all, most commissioned in 2020-2021: W
   written as kW, it seems, but the ratio is not exactly 1000. Every part carries its plant's
   commissioning date, so the parts don't date the extensions; parts exist for nearly every plant
   from 2021 and few before 2020.
4. **The dashboard API returns rows in no order** (hours of two days interleaved), so paging with
   `offset` can skip or repeat rows; `meta.count` is the number of rows returned, not the number
   that match. No filter on the run time works (`referenz_datetime_utc` in any form: HTTP 500).
5. **The register is registered late:** the PV commissioned before March 2025 holds 17 % more
   power in Bern (12 % in Luzern) in the register of September 2026 than in SRF's extract of
   March 2025 (`qa/published_figures_bfe.md`).
6. **The register's zip was not replaced in two months** (2026-09-16 to 2026-11-16, same
   sha256), although BFE says "monthly".
7. **The forecast's runs don't change either:** all 357 runs of swissgrid_project's download of
   2026-11-01 are in adele's backfill with every value equal to the kWh. Only the run of 2026-10-30
   14:00, the newest on 2026-11-01, has 7,865 rows fewer (55 hours of 143 districts): later runs
   replaced them, as the API does with every run. No run was issued on 2026-10-31 and 2026-11-01:
   the run of 2026-10-30 keeps 72 hours.
8. **The forecast's stamp is the end of the hour in UTC, also in winter.** With adele's
   correction, the national forecast (the last run of each hour, v2) fits the national estimate
   best at a shift of 0: correlation 0.989 in August, 0.984 in September, 0.958 in 1-24 October and
   0.919 in 26 October - 15 November, against 0.899 at -1 h and 0.812 at +1 h in the last period. A
   stamp in local time would give a shift of one hour more in summer.
9. **No published figure for the estimate or the forecast** in 25 searches
   (`qa/published_figures_bfe.md`).
10. **A defect of the server, outside WP5.6:** `server/src/adele_server/storage.py:346`
    (`merge_replace`) reads the stored file with the declared columns, so a table without a time
    column that gets a new column fails at every fetch ("Referenced column ... not found") until
    someone removes the stored file. Met when `plant_details` got `suspect`; worked around in the
    worktree by moving the old file out of the data folder.

## Open

- Renaud: the drafts of the three descriptors (WP7), the six examples without `verified_at`, and
  whether `pronovo_production_mwh` means the plants registered at Pronovo (the dashboard's name).
- Renaud: whether to fix finding 10.
- The server: install the three datasets with their timers; backfill the estimate from 2026-07-12
  and the forecast from 2025-10-01 (`--step-days 60`, about 2 h), fetch the register once.
- The forecast on the server soon: a run is whole only if a fetch saw it while it was the newest.
  On the Mac every run from 2026-11-16 14:00 on is whole; on the server the runs before its first
  fetch will be partial, unless the Mac's `data_nosync/bfe_pv_forecast/` is copied there first
  and the Mac keeps fetching until then.
