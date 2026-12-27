# WP5.9: weather regimes and types

Built by Claude on 2026-11-16 in the worktree `wp5.9`, at Renaud's request ("work on WP5.9").
The sub-package is defined in `docs/work-packages/WP5-datasets.md` (four datasets). The
measurements behind each choice are in the docstring of each `fetch.py`; the published figures in
`qa/published_figures_wp59.md`.

## What was built

Four datasets, one per source, all `revisions: append-only`, backfilled on the Mac with all the
history that each source holds:

| dataset | table | what | rows | fetch |
|---|---|---|---|---|
| `dwd_objective_weather_types` | `classes` | DWD's objective classes (WLK, 40): the 12 UTC analysis (`lead_h` 0) and the classes forecast by the same run (12 to 168 h), `valid_at` | 109,675, runs 1979-07-01 to 2026-11-15 | the text file, every PT6H, lookback P20000D |
| `dwd_gwl_hess_brezowsky` | `types` | Hess-Brezowsky Grosswetterlage per day, assigned by DWD's forecasters (29 + transition), with DWD's group, circulation form, cyclonality and the issue date of the PDF; `delivery_date` (Europe/Berlin, assumed) | 6,117, 2010-01-01 to 2026-09-30 | the monthly PDFs, every P7D, lookback P7300D, raw answers kept |
| `dwd_gwl_rea` | `types` | GWL-REA, DWD's objective Grosswetterlage from ERA5 (30); `delivery_date` (UTC, assumed) | 31,593, 1940-01-01 to 2026-06-30 | the CSV, every P1D, lookback P36500D, raw answers kept |
| `grams_weather_regimes` | `regimes` | the seven Atlantic-European regimes of Grams every 3 hours (life cycle, largest index, EOF cluster) and the seven indices, `valid_at` | 223,472, 1950-01-11 00 to 2026-07-04 21 UTC | the latest release on Zenodo, every P7D, lookback P30000D |

The descriptors validate; a second fetch of the same window stores nothing (each dataset); a
scheduled run takes 6 s (WLK), 8 s (GWL-REA), 17 s (Grams) and 9 min 48 s (Hess-Brezowsky, every
PDF downloaded and parsed again; none kept again, nothing new stored);
115 published figures are checks and pass (67, 34 and 14; none found for the WLK); 12 tests on
synthetic answers (`server/tests/test_weather_types_fetch.py`); the 498 tests of the server pass.
Every definition is a draft by Claude. Not on the server.

## What Claude chose

1. **One dataset per source** (open question 5 of the WP5 doc): the four sources share no fetch
   (a text file, PDFs, a CSV, a zip on Zenodo) and need different refreshes.
2. **The WLK analysis is in, as `lead_h` 0** of the same table as the forecasts. The WP5 doc left
   `wlk_daily` out (G6, WP4); WP4 is in `main`, and the analysis comes from the same file as the
   forecasts. The forecasts of a run and its analysis share `init_time`, so a forecast is compared
   with the analysis by a join on `valid_at` (an example in the descriptor). A warning says that
   the class of a day is the row with `lead_h` 0.
3. **The zone of the two daily DWD catalogues** (D26: the source states none, the author writes
   the most likely one): Europe/Berlin for Hess-Brezowsky (a German calendar day, printed as
   "Dienstag, den 01. September" by forecasters in Offenbach), UTC for GWL-REA (an algorithm on
   ERA5, which is in UTC). Both `delivery_date`, so that the descriptor says "a day of the
   source" rather than an interval of exact hours. Two searches found no statement of the hour
   for either (the "12 UTC" of the Nationalatlas article is about the WLK).
4. **Whole-file lookbacks** (G6 by lookback, D33) for the three files that hold the whole
   history (WLK P20000D, GWL-REA P36500D, Grams P30000D): a correction anywhere becomes a version.
   A scheduled run then reads every partition (569, 1,038 and 919 small files): 6 to 17 s.
5. **Hess-Brezowsky reads every PDF once a week** (P7D, lookback P7300D = every year page from
   2010 until 2029): DWD re-issues months in batches years later (on 2025-05-03 every month from
   2022-01, up to 1,188 days after the month; in 2015-2016 every month of 2010-2015), and keeps no
   old version. About 200 PDFs, 90 MB, about 10 min per run on the Mac (pypdf takes 1 to 2.5 s
   per PDF); the time limit is PT30M.
6. **Raw answers kept** (`adele.raw: keep`, D33) for the two files that DWD replaces in place: the
   PDFs (each re-issue is kept; the PDFs come back byte for byte the same between re-issues) and
   the GWL-REA CSV (one copy per quarterly update). Not for the WLK file (it changes every day:
   a copy a day, 0.8 GB a year) nor for Grams (Zenodo keeps every release).
7. **Grams follows the latest release** (the `latest` link of the Zenodo record, md5 checked):
   the Readme promises backward compatibility, and V1.3 equals V1.1 except at the end of V1.1
   (Findings). **GWL-REA is pinned to v1.6**: a new version is a new method with a new DOI, so
   `download` fails when the folder lists one, and a person reads its description first.
8. **Columns.** The two Grosswetterlage catalogues keep the abbreviation only: DWD's numbers
   differ between them from 10 on (BMa, BMz), so a join on numbers would pair different types.
   The WLK keeps its number (one per code, checked on every row) and splits its code into four
   columns (advection, cyclonality at 950 and 500 hPa, humidity), with labels that say that NO is
   north-east. Hess-Brezowsky adds DWD's Grosswettertyp, circulation form and cyclonality (fixed
   per type, from the legend and the count tables) and `issued`, the date printed on the PDF: a
   re-issue gives its month a new version even when no type changed. Grams: the regimes as names
   (AT ... GL, "no"); the EOF cluster's 0 outside 1979-2019 and at 03, 09, 15, 21 UTC is null, not
   "no regime".
9. **pypdf, not pdftotext**: the server has no pdftotext (2026-11-16). pypdf's layout mode drops
   rotated text (the day lists of 2016-2020 and the issue date there), so the parser falls back
   to its plain mode, and it takes a code printed one line above or below its day. On the
   swissgrid project's 200 monthly PDFs (2010-01 to 2026-08) it gives the same type, group,
   form and cyclonality as that project's table made with pdftotext on all 6,087 days.
10. **`fetch.py` fails on purpose** on a WLK number that does not fit its code, a GWL-REA class
    outside the 30, a Grams step that is not 3 hours after the last or whose two files differ, a
    Hess-Brezowsky month without every day once or with a wrong weekday, and a month that ended
    more than 92 days ago without a PDF.
11. **Monthly partitions** kept for these small tables: a query over all of GWL-REA (1,038 files)
    takes 236 ms, over the WLK (569) 136 ms. A partition by year (D32, choice 14) is not needed.

## Findings

- **WLK: a run reaches the file on the next day.** On 2026-11-16 at 16:53 UTC the file ended
  with the run of 2026-11-15; `Last-Modified` changes with each regeneration (16:54, 17:14) without
  a new line. A poller (`scratch_nosync/poll_wlk.py`, log `poll_wlk.log`) runs for 30 hours to
  see when the run of 2026-11-16 appears. Until then the warning says "about init_time + 29 h".
- **WLK: no revision in 15 days**: the file of 2026-11-16 equals the swissgrid project's file of
  2026-11-01 on all 61,441 forecasts and 6,148 analyses in common. Ten leads from 2003 (2002 has
  runs of both kinds), not from 2002-03-16 as noted before.
- **WLK: the order of the letters is confirmed**: letter 3 is the cyclonality near the ground,
  letter 4 aloft (Bissolli, Dittmann and Lang, Nationalatlas Bundesrepublik Deutschland vol. 3,
  2003, pp. 62-63). The swissgrid project had it as unverified.
- **Grams: a release changes only the last days of the one before.** V1.1 (to 2025-07-26 21 UTC)
  against V1.3: on the 220,728 common steps the seven indices, the EOF cluster and the regime of
  the largest index are identical; the life-cycle regime differs on 29 steps, all in the last
  3.6 days of V1.1. A warning says so.
- **GWL-REA**: the CSV of 2026-11-16 is the swissgrid project's copy of 2026-11-01, byte for
  byte. All 34 figures of James and Ostermöller (2026) match: the 30 frequencies of Table 1, the
  BMz frequencies of 1951-1987 and 1988-2024, the BMz days of the summers 2024 (37) and 2022 (27).
- **Hess-Brezowsky**: September 2026 appeared on 2026-11-02 (33 days after the month); the PDFs
  of 2025-12 and 2026-08 are byte for byte the swissgrid project's copies. The backfill read 201
  PDFs (90 MB) in 9 min and keeps them as raw answers (52 MB compressed). DWD's yearly counts per
  circulation form (December PDFs, 2010-2025) match the day lists in 63 of 64 cases; the one that
  differs is DWD's December 2022 table (HNa 0 for 3 days). The four counts of June and July 2016
  that wetterdienst.de published in August 2016 match too: the types of those months as adele
  holds them give the counts of August 2016. 20 of the 1,444 runs of a type other than U are shorter than three days.
- **YAML reads the code NO as false**: the first fetch of the WLK failed with "values not declared
  in categories: ['NO']" until the value was quoted. Added to `skills/common-traps.md`.

## Open

1. Renaud: the definitions (all drafts), and the choices above, in particular 2 (the analysis in
   the table of the forecasts), 3 (the zones), 5 and 7.
2. WLK: no published figure found (one search; two articles of wetterdienst.de count days of the
   subjective classification, not of the WLK). Renaud's documents, or DWD's Klimastatusbericht.
3. WLK: the poller's answer on when a run appears; then the warning and maybe the refresh.
4. The server: the install, after the review. `fetch.py` of Hess-Brezowsky needs pypdf (uv
   installs it from the script block); its weekly run takes about 10 min on the Mac.
5. Not built: Grams' life cycles (onset, maximum and decay of each episode: a period with its own
   end, G2b), DWD's PDFs of whole years 2010-2015 (the monthly PDFs print the same days), the
   short texts of the Hess-Brezowsky PDFs (prose per episode).
