# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch the hourly PV estimate per district of the BFE energy dashboard.

Source: the public API of the energy dashboard (energiedashboard.ch), dataset
`pv-stromproduktion-estimate` ("PV-Stromproduktion (Schätzung, täglich)"), no key. Guide:
https://www.bfe-ogd.ch/apiguide_edb_de_en.pdf (Feb 2026). GET /api/v1/datasets/<id>/data with
`from` and `to` (ISO 8601, both inclusive) on `datetime_utc`, `limit` (at most 1000) and `offset`.
Parser after swissgrid_project (`code/datasets/fetch_bfe.py`, `build_bfe.py`, 2026-11-01).

Measured on 2026-11-16 (scratch probes, WP5.6) and by swissgrid_project on 2026-11-01:

- 143 districts, one row per district and hour, six columns: `datetime_utc`, `bezirk`, and four
  integers in kWh: `pv_produktion_schaetzung_kwh`, `pv_produktion_pronovo_schaetzung_kwh`,
  `pv_produktion_schaetzung_fehler_lower_kwh`, `..._upper_kwh`. The meta answer lists the same
  schema; `fetch` stops on another set of columns.
- `datetime_utc` is the start of the hour, UTC: swissgrid_project's test against solar noon (the
  output-weighted centre of each day lies 7 minutes before solar noon if read as the start, 67
  minutes before if read as the end) and the best correlation with ENTSO-E solar and Pronovo at
  a shift of 0 h.
- The rows come in no order (2026-11-16: hours of two days interleaved), so paging with `offset`
  can skip or repeat rows. This file asks windows of 6 hours for all districts (143 x 6 = 858
  rows, under the limit of 1000) and no offset; an answer of 1000 rows is split in two.
- `meta.count` is the number of rows returned (capped at `limit`), not the number that match.
- An answer of 858 rows takes 2.5 to 3.5 s. A month is about 120 answers.
- Coverage: from 2026-07-12 00:00 UTC. On 2026-11-16 at 15:00 UTC the last hour was 2026-11-15
  23:00 (the dashboard adds the previous day once a day, `updatedAt` 14:02 UTC). Three whole UTC
  days have no row: 2026-08-18, 2026-10-02 and 2026-10-20 (the meta's `totalRecords`, 425,568 =
  143 x 2,976 hours, is the span to 2026-11-15 minus these 72 hours).
- No revision in 15 days: the 367,224 rows of 2026-07-12 .. 10-29 that swissgrid_project
  downloaded on 2026-11-01 are all here on 2026-11-16, with the same four values in whole kWh, and
  no other row (the three days above were missing on both dates).
- Values: 0 at night, never negative or null in 2026-07-12 .. 10-29 (367,224 rows,
  swissgrid_project); lower <= value <= upper in every daylight row.

What this file does:

- `delivery_start` = `datetime_utc`. kWh in the hour --> MWh (/ 1000), which is also the mean
  power in MW over the hour.
- Keeps the rows with `delivery_start` in [start, end).
- Stops on an unknown column, a duplicated (hour, district), a row outside the window asked, or
  an answer that is not 200 after 5 tries.
"""
from __future__ import annotations

import datetime as dt
import time

import pandas as pd
import requests

API = "https://energiedashboard.ch/api/v1/datasets"
DATASET = "pv-stromproduktion-estimate"
LIMIT = 1000
CHUNK = dt.timedelta(hours=6)  # 143 districts x 6 hours = 858 rows < LIMIT
COLUMNS = {
    "pv_produktion_schaetzung_kwh": "production_mwh",
    "pv_produktion_pronovo_schaetzung_kwh": "pronovo_production_mwh",
    "pv_produktion_schaetzung_fehler_lower_kwh": "lower_mwh",
    "pv_produktion_schaetzung_fehler_upper_kwh": "upper_mwh",
}
SOURCE_COLUMNS = {"datetime_utc", "bezirk", *COLUMNS}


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
    """Every row with lo <= datetime_utc < hi (lo and hi on whole hours)."""
    rows = _get({"from": _iso(lo), "to": _iso(hi - dt.timedelta(milliseconds=1)), "limit": LIMIT})
    if len(rows) < LIMIT:
        return rows
    if hi - lo <= dt.timedelta(hours=1):
        raise RuntimeError(f"more than {LIMIT} rows in the hour {lo}: more districts than expected")
    mid = lo + (hi - lo) // 2
    mid = mid.replace(minute=0, second=0, microsecond=0)
    return _rows(lo, mid) + _rows(mid, hi)


def _floor(t: dt.datetime) -> dt.datetime:
    return t.astimezone(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)


def _chunks(start: dt.datetime, end: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    """[start, end) widened to whole hours, cut into windows of CHUNK."""
    lo, last = _floor(start), _floor(end)
    if last < end:
        last += dt.timedelta(hours=1)
    out = []
    while lo < last:
        out.append((lo, min(lo + CHUNK, last)))
        lo = out[-1][1]
    return out


def frame(records: list[dict]) -> pd.DataFrame:
    """API records --> the table by_district (all rows, no window filter)."""
    out_cols = ["delivery_start", "district", *COLUMNS.values()]
    if not records:
        return pd.DataFrame({c: pd.Series(dtype="datetime64[us, UTC]" if c == "delivery_start" else
                                          "string" if c == "district" else "float64") for c in out_cols})
    df = pd.DataFrame.from_records(records)
    if set(df.columns) != SOURCE_COLUMNS:
        raise RuntimeError(f"columns changed: {sorted(set(df.columns) ^ SOURCE_COLUMNS)}")
    df["delivery_start"] = pd.to_datetime(df["datetime_utc"], utc=True, format="ISO8601").astype("datetime64[us, UTC]")
    df["district"] = df["bezirk"].astype("string")
    for src, dst in COLUMNS.items():
        df[dst] = pd.to_numeric(df[src], errors="raise").astype("float64") / 1000
    df = df[out_cols]
    dup = df.duplicated(["delivery_start", "district"], keep=False)
    if dup.any():
        raise RuntimeError(f"{int(dup.sum())} rows share an hour and a district, e.g. {df[dup].head(2).to_dict('records')}")
    return df.sort_values(["delivery_start", "district"]).reset_index(drop=True)


def fetch(start: dt.datetime, end: dt.datetime) -> pd.DataFrame:
    records = []
    for lo, hi in _chunks(start, end):
        part = _rows(lo, hi)
        bad = [r["datetime_utc"] for r in part if not (lo <= pd.Timestamp(r["datetime_utc"]) < hi)]
        if bad:
            raise RuntimeError(f"{len(bad)} rows outside [{lo}, {hi}), e.g. {bad[:3]}")
        records += part
    df = frame(records)
    return df[(df["delivery_start"] >= start) & (df["delivery_start"] < end)].reset_index(drop=True)
