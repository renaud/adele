# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch the runs of the hourly PV forecast per district of the BFE energy dashboard.

Source: the public API of the energy dashboard (energiedashboard.ch), dataset
`pv-stromproduktion-estimate-prognose` ("PV-Stromproduktion (Prognose, bezirklich)"), no key.
Guide: https://www.bfe-ogd.ch/apiguide_edb_de_en.pdf (Feb 2026). GET /api/v1/datasets/<id>/data
with `from` and `to` (ISO 8601, both inclusive) on `datetime_utc`, `limit` (at most 1000),
`offset` and `filters` (text and numbers only). Parser after swissgrid_project
(`code/datasets/fetch_bfe.py`, `build_bfe.py`, `snapshot_bfe_edb.py`).

Measured on 2026-11-16 (scratch probes, WP5.6) and by swissgrid_project on 2026-11-01 (its copy of
the whole history: 1,297,010 rows, 357 runs, 143 districts):

- The API keeps ONE row per target hour and district: the one of the last run that covered it.
  So a run is whole only until the next run comes out; afterwards it keeps the hours that the next
  run doesn't cover (about 24). In the history, no run holds a forecast of the next day (a lead of
  12 h or more is 1.1 % of the rows), and 7.3 % of the rows target an hour more than 24 h before
  their run (down to -367.6 h: runs that filled a past stretch after a pause).
- `referenz_datetime_utc` is the time of the run. Since 2026-07-30, one run a day at about 14:00
  UTC (14:00:24.678 on 2026-11-16); before, mostly in the morning; two runs on 6 days, none on 28
  days of 379. Every run of the history holds all 143 districts with the same target hours, and
  its districts share one `referenz_datetime_utc`.
- A run reaches about 4.7 days ahead (the run of 2026-11-16 14:00: target hours to 2026-11-20
  06:00, API stamp).
- `datetime_utc` of this dataset is the END of the hour (one hour later than the estimate's):
  swissgrid_project's tests on the whole history (the output-weighted centre of each day lies 55 to
  68 minutes after solar noon in every month 2025-11 .. 2026-10 if read as the start; the best
  correlation with the estimate at a shift of one hour).
- No filter on `referenz_datetime_utc` works: every form tried (`=2026-11-15`, `=>=...`, `===...`)
  answers 500. So a fetch asks target hours and keeps the runs of its window.
- Rows come in no order, so paging with `offset` can skip or repeat rows. This file asks windows
  of 6 hours for all districts (143 x 6 = 858 rows, under the limit of 1000) and no offset; an
  answer of 1000 rows is split in two. An answer of 858 rows takes about 3.5 s.
- Two sets of columns: the runs up to 2026-07-27 08:05 UTC (949,377 rows) carry an error band
  (`..._fehler_lower_kwh`, `..._upper_kwh`) and no quantile; the runs from 2026-07-27 09:52 on
  (the model update of 2026-07-28: satellite radiation, 20 members) carry 12 quantiles
  (`pv_produktion_{wetter,modell,gesamt}_fehler_{p5,p25,p75,p95}_kwh`) and no band. Never both,
  never neither. The quantiles are of the production, not of an error: p5 <= p25 <= p75 <= p95 and
  the point forecast lies inside [p5, p95] in every daylight row.
- 732 rows of the runs of 2025-11-04 to 2025-11-06 hold 100 to 11,155 MWh in one district and
  hour, at night or after sunset (every other row of the old model is under 92.3 MWh).

What this file does:

- `delivery_start` = `datetime_utc` - 1 h; `issued_at` = `referenz_datetime_utc`. kWh --> MWh
  (/ 1000), which is also the mean power in MW over the hour. `model_version` from the set of
  columns: v1 (band), v2 (quantiles). `suspect` = 'spike' for a v1 row above 100 MWh.
- The window [start, end) is on `issued_at`. A first answer (the next 6 hours) gives the newest
  run. If it is older than `start`, nothing to fetch. If the window lies before the newest run
  (the server asks the gaps between the stored runs: three per hourly fetch with a lookback of a
  day), one answer for one district from start - 2 days to `end` tells whether any run of the
  window holds rows; none, nothing to fetch (`_any_run`). Without it, a scheduled fetch that found
  nothing new took 9 minutes (2026-11-16). Else the target hours from start - 16 days
  (REACH_BACK) to min(end, newest run) + 6 days (REACH_AHEAD) are read, and the rows of the runs
  issued in [start, end) kept. A row of such a run that targets an hour more than 16 days before
  `start` is not fetched.
- When the window holds the newest run, the first answer is asked again at the end: if a newer
  run came out meanwhile, the fetch fails (the next fetch tries again), because the new run may
  have replaced hours of the newest one between two answers.
- Stops on a run without all districts of the first answer, a run whose districts don't have the
  same target hours, an unknown column, a duplicated (run, hour, district), a row with neither or
  both sets of columns, or an answer that is not 200 after 5 tries.
"""
from __future__ import annotations

import datetime as dt
import time

import pandas as pd
import requests

API = "https://energiedashboard.ch/api/v1/datasets"
DATASET = "pv-stromproduktion-estimate-prognose"
LIMIT = 1000
CHUNK = dt.timedelta(hours=6)  # 143 districts x 6 hours = 858 rows < LIMIT
REACH_BACK = dt.timedelta(days=16)  # oldest target hour of a run before its time: -15.3 days measured
REACH_AHEAD = dt.timedelta(days=6)  # last target hour after the run's time: +4.7 days measured
SPIKE_MWH = 100  # v1 rows above it: 732 rows of 2025-11-04 .. 06; every other v1 row is under 92.3
DETECT_BACK = dt.timedelta(days=2)  # a run keeps hours from at least 36 h before its window (see _any_run)
DETECT_MAX = dt.timedelta(days=40)  # one district, one row per hour: under LIMIT rows in one answer

BAND = {"pv_produktion_schaetzung_fehler_lower_kwh": "lower_mwh",
        "pv_produktion_schaetzung_fehler_upper_kwh": "upper_mwh"}
QUANTILES = {f"pv_produktion_{src}_fehler_p{q}_kwh": f"{dst}_p{q}_mwh"
             for src, dst in (("wetter", "weather"), ("modell", "model"), ("gesamt", "total"))
             for q in (5, 25, 75, 95)}
VALUES = {"pv_produktion_schaetzung_prognose_kwh": "production_mwh",
          "pv_produktion_pronovo_schaetzung_prognose_kwh": "pronovo_production_mwh",
          **BAND, **QUANTILES}
SOURCE_COLUMNS = {"datetime_utc", "bezirk", "referenz_datetime_utc", *VALUES}
OUT_COLUMNS = ["issued_at", "delivery_start", "district", "model_version", *VALUES.values(), "suspect"]


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def _get(params: dict) -> list[dict]:
    """One answer of /data. Retries a connection error, a timeout or a 429/5xx answer."""
    url = f"{API}/{DATASET}/data"
    for attempt in range(5):
        try:
            r = requests.get(url, params=params, timeout=120)
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == 4:
                raise RuntimeError(f"{type(e).__name__} on {url} {params}: {e}") from e
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r.json()["data"]
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 4:
            time.sleep(5 * (attempt + 1))
            continue
        raise RuntimeError(f"HTTP {r.status_code} on {r.url}: {r.text[:300]}")
    raise AssertionError("unreachable")


def _rows(lo: dt.datetime, hi: dt.datetime) -> list[dict]:
    """Every row with lo <= datetime_utc < hi (API stamps, whole hours)."""
    rows = _get({"from": _iso(lo), "to": _iso(hi - dt.timedelta(milliseconds=1)), "limit": LIMIT})
    if len(rows) < LIMIT:
        return rows
    if hi - lo <= dt.timedelta(hours=1):
        raise RuntimeError(f"more than {LIMIT} rows in the hour {lo}: more districts than expected")
    mid = (lo + (hi - lo) // 2).replace(minute=0, second=0, microsecond=0)
    return _rows(lo, mid) + _rows(mid, hi)


def _floor(t: dt.datetime) -> dt.datetime:
    return t.astimezone(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)


def _chunks(lo: dt.datetime, hi: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    """[lo, hi) widened to whole hours, cut into windows of CHUNK."""
    lo, last = _floor(lo), _floor(hi)
    if last < hi:
        last += dt.timedelta(hours=1)
    out = []
    while lo < last:
        out.append((lo, min(lo + CHUNK, last)))
        lo = out[-1][1]
    return out


def _probe(now: dt.datetime) -> list[dict]:
    """The rows of the next 6 hours: they belong to the newest run (it replaced them)."""
    return _rows(_floor(now), _floor(now) + CHUNK)


def _any_run(start: dt.datetime, end: dt.datetime, districts: set[str]) -> bool:
    """Whether a run issued in [start, end) holds rows, asked of one district in one answer.

    For a window that lies before the newest run (the server asks the gaps between the stored
    runs). Every run holds every district with the same hours, so one district answers for all. A
    run issued in [start, end) keeps the hours from its first target hour (13 to 35 h before the
    run, or earlier for a run that fills a past stretch) to the first target hour of the next run
    (as early as 36 h before that run): it keeps hours in [start - 2 days, end). False only when
    the answer holds none; a window too long for one answer counts as holding a run.
    """
    lo, hi = _floor(start - DETECT_BACK), _floor(end) + dt.timedelta(hours=1)
    if hi - lo > DETECT_MAX:
        return True
    one = sorted(d for d in districts if d.isalpha())[0]  # a plain name: `filters` splits at commas
    rows = _get({"from": _iso(lo + dt.timedelta(hours=1)), "to": _iso(hi + dt.timedelta(hours=1) - dt.timedelta(milliseconds=1)),
                 "limit": LIMIT, "filters": f"bezirk==={one}"})
    if len(rows) >= LIMIT:
        return True
    return any(start <= pd.Timestamp(r["referenz_datetime_utc"]).to_pydatetime() < end for r in rows)


def _ts(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, utc=True, format="ISO8601").astype("datetime64[us, UTC]")


def frame(records: list[dict]) -> pd.DataFrame:
    """API records --> the table by_district (all rows, no window filter)."""
    if not records:
        return pd.DataFrame({c: pd.Series(dtype="datetime64[us, UTC]" if c in ("issued_at", "delivery_start") else
                                          "string" if c in ("district", "model_version", "suspect") else "float64")
                             for c in OUT_COLUMNS})
    df = pd.DataFrame.from_records(records)
    if set(df.columns) != SOURCE_COLUMNS:
        raise RuntimeError(f"columns changed: {sorted(set(df.columns) ^ SOURCE_COLUMNS)}")
    df["issued_at"] = _ts(df["referenz_datetime_utc"])
    df["delivery_start"] = _ts(df["datetime_utc"]) - pd.Timedelta(hours=1)  # the API stamps the end of the hour
    df["district"] = df["bezirk"].astype("string")
    for src, dst in VALUES.items():
        df[dst] = pd.to_numeric(df[src], errors="raise").astype("float64") / 1000
    band = df[list(BAND.values())].notna().all(axis=1)
    quant = df[list(QUANTILES.values())].notna().all(axis=1)
    odd = ~(band ^ quant) | (df[list(BAND.values())].notna().any(axis=1) & ~band) | (
        df[list(QUANTILES.values())].notna().any(axis=1) & ~quant)
    if odd.any():
        raise RuntimeError(f"{int(odd.sum())} rows with neither or both sets of columns (band, quantiles), "
                           f"e.g. {df.loc[odd, ['referenz_datetime_utc', 'datetime_utc', 'bezirk']].head(2).to_dict('records')}")
    df["model_version"] = pd.Series(["v1" if b else "v2" for b in band], index=df.index, dtype="string")
    df["suspect"] = pd.Series(pd.NA, index=df.index, dtype="string")
    df.loc[band & (df["production_mwh"] > SPIKE_MWH), "suspect"] = "spike"
    df = df[OUT_COLUMNS]
    key = ["issued_at", "delivery_start", "district"]
    dup = df.duplicated(key, keep=False)
    if dup.any():
        raise RuntimeError(f"{int(dup.sum())} rows share a run, an hour and a district, e.g. {df[dup].head(2).to_dict('records')}")
    return df.sort_values(key).reset_index(drop=True)


def check_runs(df: pd.DataFrame, districts: set[str]) -> None:
    """Every run holds every district, and its districts the same target hours."""
    for run, g in df.groupby("issued_at"):
        missing = districts - set(g["district"])
        if missing:
            raise RuntimeError(f"run {run}: {len(missing)} districts missing, e.g. {sorted(missing)[:3]}")
        per = g.groupby("district")["delivery_start"].agg(["count", "min", "max"])
        if len(per.drop_duplicates()) > 1:
            raise RuntimeError(f"run {run}: the districts don't have the same target hours ({len(per.drop_duplicates())} "
                               "different sets): a run published in part?")


def fetch(start: dt.datetime, end: dt.datetime) -> pd.DataFrame:
    now = dt.datetime.now(dt.timezone.utc)
    probe = _probe(now)
    if not probe:
        raise RuntimeError(f"no forecast for the hours after {_floor(now)}: the dashboard published no run for about 5 days?")
    districts = {r["bezirk"] for r in probe}
    newest = pd.Timestamp(max(r["referenz_datetime_utc"] for r in probe)).to_pydatetime()
    if newest < start:
        return frame([])
    if newest >= end and not _any_run(start, end, districts):
        return frame([])
    records = []
    for lo, hi in _chunks(start - REACH_BACK, min(end, newest + dt.timedelta(seconds=1)) + REACH_AHEAD):
        records += _rows(lo + dt.timedelta(hours=1), hi + dt.timedelta(hours=1))  # API stamps: end of the hour
    if start <= newest < end:
        again = _probe(dt.datetime.now(dt.timezone.utc))
        latest = pd.Timestamp(max(r["referenz_datetime_utc"] for r in again)).to_pydatetime() if again else None
        if latest != newest:
            raise RuntimeError(f"a new run ({latest}) came out during the fetch of the run {newest}: try again")
    df = frame(records)
    df = df[(df["issued_at"] >= start) & (df["issued_at"] < end)].reset_index(drop=True)
    check_runs(df, districts)
    return df
