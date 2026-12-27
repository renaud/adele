# Common traps in datasets

Shared by the skills `add-dataset` and `review-dataset`. In `add-dataset`, each trap is a
question that the data analyst answers. In `review-dataset`, each trap is a check against the
data.

When a review or a QA question finds a trap that is not listed here, add it.

## Time

- Does the timestamp of the source mark the start or the end of the interval?
- Do two tables of one source stamp the same way? The BFE energy dashboard stamps its PV estimate
  at the start of the hour and its PV forecast at the end (2026-11-01, solar noon test on a year of
  data): a join on the raw stamps is one hour off.
- Is the timestamp of the source in UTC or in local time? If local, which zone?
- Clock changes: do the days of the change have 23 and 25 hours (92 and 100 quarter hours)?
  Is the repeated hour in autumn present twice, or merged?
- Which time zone defines a "day", a "month" (e.g. the delivery day in CET/CEST)?
- Did the resolution change over the history (e.g. 60 --> 15 minutes on 2025-10-01 for
  day-ahead prices)? A plain average over such a period weighs the two parts differently.
- Did it change on the same date for every series? ENTSO-E day-ahead prices, measured
  2026-11-13: FR from delivery day 2025-09-30, DE_LU from 2025-10-01, CH from 2026-11-04.
  Then one list of periods per dataset is wrong; store the resolution per row.
- Is the published resolution the resolution of the market? FR's day-ahead prices of delivery
  day 2025-09-30 come as 96 quarter-hours, but the four quarters of every hour are equal: the
  auction was still hourly. Averages are not affected; counts of intervals are (4 per hour).

## Fetching

- Does the API return rows in a stable order? The BFE energy dashboard returns them in no order
  (2026-11-16), so paging with `offset` can skip or repeat rows: ask windows that fit in one
  answer (`datasets/bfe_pv_estimate/fetch.py`). Does the count in the answer say how many rows
  match, or how many were returned? There, how many were returned (capped at the limit).
- With `revisions: none`, the server calls `fetch()` once per gap between the stored values of
  the window column in the lookback (`ingest.windows_to_fetch`), and nearly every gap holds
  nothing. A `fetch.py` that reads a wide range for each gap repeats it: `bfe_pv_forecast` took 9
  minutes for a scheduled fetch with nothing new, then 11 s once a gap that holds no run cost one
  small answer (`_any_run`, 2026-11-16).
- Does the API cut a long request without an error? ENTSO-E does, by more than one rule: a
  one-year request of day-ahead prices (one series per day) returned 100 days, and a 90-day
  request for FR (15-minute prices) returned 73 days. Check that each response covers the
  window it was asked for; counting series is not enough.
- Does the client library reshape the data? entsoe-py's pandas client resamples day-ahead
  prices before 2025-10-01 to hourly with `.first()`, which keeps the first quarter-hour of a
  15-minute series. Measure on the raw response.
- entsoe-py's pandas client drops one hour per year (2024-12-31 00:00 CET was missing from a
  request for 2024; measured 2026-11-13) and includes the row at the requested end.
- Does the source publish several series for one key? ENTSO-E DE_LU has two day-ahead
  series (sequence 1 and 2); without a filter, each timestamp comes twice.
- Does an error message hold a secret? requests writes the URL in its errors, and ENTSO-E's
  token is in the URL (2026-11-15, `datasets/entsoe_wind_solar_forecast/fetch.py`, `_redact`).
  The server removes the declared secrets from what `fetch.py` prints (D34), but not from a
  file that `fetch.py` writes, such as the URL of a kept answer (D33): keep the token out of it.
- Does the source refuse requests when it is busy? ENTSO-E answered HTTP 599 ("Unable to access
  service within time limit") to one request in about 300 while four backfills shared one token
  (2026-11-15): retry an answer 5xx before failing the window.
- Does the source rename its files? EBAS gives each revision a new file name, and its
  near-real-time files got a new name every few hours (2026-11-16: the file of 12:10 UTC was gone
  at 16:30). Read the list at each fetch, and read it again when a file is gone.
- Is every file whole? MeteoSwiss's archive files of two satellite products for May 2026 have
  720 of 744 time stamps missing and their hours in another order (found 2026-11-16). Check each
  file's time axis against the span in its name before reading the values by position.

## Values

- Power or energy? Is a value the mean over the interval (MW), an instantaneous reading, or
  the energy of the interval (MWh)? Summing MW over 15-minute rows is wrong by a factor of 4.
- Sign convention: which direction is positive for flows, imbalances, net positions?
- Flows per direction: gross (both directions above 0 in the same interval) or net (one of
  them 0)? ENTSO-E's physical flows on the CH-DE border are gross: both directions above 0 in
  658 of 756 quarter-hours (2026-11-08 to 2026-11-15). Keep both directions on one row, so
  that the net flow is a difference and no query adds the two.
- Currency, and whether it changed.
- Missing against zero: does the source write 0, an empty cell, or a sentinel (-999, 9999)
  when a value is missing?
- Does the reader mask the missing value? The swissgrid project's extract of MeteoSwiss's
  satellite grid held inf in 1,734 rows of 58 hours: cells without a value that its reader did
  not mask became inf in the block means (found 2026-11-16). Set to null anything not finite or
  outside the physical range.
- Preliminary against final values: are recent values provisional?

## Keys and codes

- Is the declared key unique in the data? Does the source deliver duplicates?
- Did codes change over time (bidding zones split or merged, production types renamed)?
- Does one name mean different things at different sources (DE, DE_LU, DE_AT_LU)?
- Does the source publish one border under two areas with different values? ENTSO-E's
  flows on the Swiss-German border for the country DE and for the bidding zone DE_LU are equal
  except in 2025, where 24,782 of 35,040 quarter-hours differ; Swissgrid's figures agree with
  DE. Asking both would also count the border twice.
- Does a total row sit among the detail rows (e.g. a zone "EU" next to the countries)?
- Do the channels of one series differ between files? EBAS's aethalometer: 520 nm at level 2,
  525 nm at level 1.5; the exact wavelengths of a sun photometer differ per file (367.5 to 368.6
  nm for the nominal 368). Key on the nominal value and keep the exact one in a column.
- Does a code read as something else in YAML? YAML reads `NO`, `no`, `yes`, `on` and `off` as
  booleans: DWD's wind code NO (north-east) failed the fetch as "values not declared in
  categories" until quoted in `datapackage.yaml` (2026-11-16); the Grams regime `no` (no regime)
  is quoted for the same reason.
- Is the total the sum of its parts? ENTSO-E wind and solar forecasts (measured 2026-11-15): IT
  equals the sum of its zones, but DE_LU's day-ahead solar and onshore wind exceed the sum of
  the four German TSO areas (Luxembourg; Austria in DE_AT_LU), while its intraday forecast
  equals it. A published "Germany" can be either.

## Revisions and coverage

- Does the source revise past values? Until how long after delivery?
- Is a daily file the same as the archive that replaces it? Measure it per product: MeteoSwiss's
  satellite daily files equal the monthly archive, while its daily relative sunshine changes by
  up to 8 percentage points in the monthly file (2026-11-16).
- Gaps: periods without data, and whether the source fills them later.
- Did the definition or the method change at some date (a break in the series)?
- Is a value stuck? ENTSO-E's FR offshore wind forecast holds exactly 240 MW for five days
  (2023-12-30 to 2024-01-04): long runs of one value are often a frozen feed.
- Does the source keep every forecast run, or only the last one? The BFE dashboard keeps one row
  per target hour, from the last run: a backfill finds no forecast of the next day, only the
  hours that the next run didn't cover (`datasets/bfe_pv_forecast`). Only fetches made while a
  run is the newest keep it whole.
- Is a forecast really a forecast? ENTSO-E's Italian day-ahead solar "forecast" at 2015-03-20
  11:00 UTC equals the real infeed that ENTSO-E published for that hour, not the forecast it
  published (`entsoe_wind_solar_forecast_neighbours`); the Swiss load forecast is a copy of the
  actual load in 2021-2022 (`entsoe_load`).
- Does the dataset cover what its title says (all plants, or only those above a size limit)?
