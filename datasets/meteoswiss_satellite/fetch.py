# /// script
# requires-python = ">=3.12"
# dependencies = ["netCDF4>=1.7", "numpy>=2", "pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch an extract of MeteoSwiss's satellite grids (open data, STAC): hourly global radiation
(SIS), diffuse radiation (SISDIF) and cloud fractional cover (CFC) from the satellite-derived
grid, and the daily relative sunshine duration (SrelD) from the surface-derived grid, at the
cell of each SwissMetNet station and as means over blocks of 0.25 degree.

Four tables: satellite_at_stations, satellite_by_block (hourly), relative_sunshine_at_stations,
relative_sunshine_by_block (daily). The full grids are out of scope (SPEC.md, Non-goals).

Measured 2026-11-16 (WP5.8; scripts in the worktree's scratch_nosync/tools/):

- STAC collection ch.meteoschweiz.ogd-satellite-derived-grid, 78 items. Item `archive-ch`: one
  netCDF per product and month, hourly, `ogd-satellite-derived-grid-archive.msg.<p>.h_ch02.
  lonlat_<YYYYMM01000000>_<last day>230000.nc`, from 2004-01; about 72 MB each (sis September
  2026: 71,564,672 bytes, 4.8 s from the Mac). The month appears in the archive about 7 days
  after its end for cfc and sisdif (October 2026 on 2026-11-07), about 26 days after for sis and
  sisdir (September 2026 on 2026-10-26).
- Items `<YYYYMMDD>-ch`: one hourly file per product and day, `ogd-satellite-derived-grid.msg.
  <p>.h_ch02.lonlat_<day>000000_<day>230000.nc` (2.4 MB), published the next day at about
  12:16-12:21 UTC, kept about 58 days. Two of the 60 daily items of 2026-09-17 to 2026-11-17
  had no files (2026-10-02, 2026-10-20): such a day comes only with the month's archive file.
- The daily file of 2026-09-20 equals the archive file of September 2026 for sis in every cell
  and hour (product v4.2.0, both). Files are CM SAF GeoSatClim products (MSG/SEVIRI).
- Grid: lat 45.75 to 47.875 (103 cells), lon 5.75 to 10.75 (241 cells), step 1/48 degree
  (0.0208333), WGS84 cell centres. Values exist over the whole box, also outside Switzerland.
  SIS and SISDIF in W/m2 (`W.m-2`), CFC in % (0 to 100, whole numbers); CFC also at night.
- Time: `hours since <day> 00:00`, values 0..23, no bounds. The stamp T is the START of the
  hour [T, T+1h): against station GHI per 10 minutes (swissgrid project, smn_tenmin, 8 stations,
  September 2026), SIS gives RMSE 53 W/m2 for [T, T+1h), 75 for [T-20min, T+40min), 91 for
  [T-30min, T+30min), 142 for [T-1h, T); and against hourly station GHI at lag 0, -1 h, +1 h
  for every year 2019-2026, RMSE 89-96 W/m2 at lag 0 against 135-166 at one hour off.
- Missing values: the swissgrid project's extract of the archive (sis, 2015-2026) held inf in
  1,734 rows of 58 hours (2015-11-15, 2017-11-07, 2018-05-07, 2021-05-05/06, 2021-06-05/06,
  2022, 2024): cells without a value that were not masked. Here any value that is not finite
  or outside the physical range is null, and a block mean is null unless every cell has a value.
- STAC collection ch.meteoschweiz.ogd-surface-derived-grid: SrelD ("daily sunshine duration
  relative to max possible", percent), 1 km grid in LV95 (Swiss coordinates), 370 x 240 cells,
  values only over Switzerland (47.9 % of the cells null). From 1971. One file per year in
  `archive-ch` (130 MB for 2025), one per month in items `<YYYYMM>-ch` (`-last`, 11 MB, the last
  14 months), one per day in items `<YYYYMMDD>-ch` (1.1 MB, published the next day at about
  12:17 UTC). It combines stations and satellite (Frei et al. 2015, Int. J. Clim. 35, 4471).
- SrelD is revised once: the monthly file of September 2026 (made 2026-10-25) differs from the
  daily files of 2026-09-17 to 2026-09-30 at 2,179 of 2,212 station cells; absolute difference
  median 0.04, 90th percentile 0.55, 99th 1.46, maximum 8.33 percentage points (2026-09-29), for
  the block means maximum 3.62. The year's file equals the month's file in every cell (December
  2025: the -last file of 2026-01-09 and the archive file of 2025). So the most final file is
  used: the year's file, else the month's, else the day's.
- The satellite daily files equal the archive files for sis, sisdif and cfc in every row of
  2026-09-17 to 2026-09-30 (113,568 rows at stations and blocks).

Choice of file per product and day: the archive (month or year) when it holds the day, else the
month's `-last` file (SrelD only), else the day's file. A day without any file gives no row. A
day of the hourly tables gets rows only when the files of all three products were read for it: a
row is never written with a product left out because its file was missing (with `revisions:
overwrite`, such a row would replace a complete one). An hour that one file lacks leaves that
product null: the archive lacks hours (2015: 753 hours of sisdif or cfc where sis exists, found by
comparing with the swissgrid project's sis extract).

Broken files (measured 2026-11-16): the archive files of sisdif and cfc of May 2026 have 720 of
their 744 time values missing, and their slices are ordered by hour of the day, then day (the
"daily" means of sisdif draw one diurnal cycle over the month). A file whose time axis is not
distinct steps of the span in its name, in order, is read as missing (BrokenFile), and its days
are taken from the next best file; May 2026 has none left, so it has no hourly row.

Compared with the swissgrid project's extract of sis (2015 to 2026-09, built with xarray from the
same archive): every value that both hold is equal (largest difference 0.0011, its float32 block
means); its inf values (1,734) are null here.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import sys
import time

import numpy as np
import pandas as pd
import requests

STAC = "https://data.geo.admin.ch/api/stac/v1/collections"
SAT = "ch.meteoschweiz.ogd-satellite-derived-grid"
SURF = "ch.meteoschweiz.ogd-surface-derived-grid"
STATIONS_URL = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv"
PRODUCTS = {"sis": "SIS", "sisdif": "SISDIF", "cfc": "CFC"}  # product in the file name: variable in the file
VALID = {"sis": (0.0, 1500.0), "sisdif": (0.0, 1500.0), "cfc": (0.0, 100.0), "srel": (0.0, 100.0)}
# The satellite grid (cell centres): lat0 + k/48, lon0 + k/48. A block is 12 x 12 cells = 0.25 degree.
LAT0, LON0, NLAT, NLON, STEP = 45.75, 5.75, 103, 241, 1 / 48
BLOCK = 12
MIN_BLOCK_CELLS = 72  # the last column of the grid (lon 10.75) would make blocks of 7 or 12 cells: left out
# The SrelD grid: LV95 cell centres E0 + 1000 i, N0 + 1000 j.
E0, N0, NE, NN = 2474500.0, 1064500.0, 370, 240
UTC = dt.timezone.utc
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "adele-fetch/1 (open data)"

# The span in the name: first and last hour. Nearly always 00:00 and 23:00; the cfc archive of July
# 2015 starts at 01:00 (lonlat_20150701010000_...), the only exception on 2026-11-17.
SAT_RE = re.compile(r"^ogd-satellite-derived-grid(-archive)?\.msg\.([a-z]+)\.h_ch02\.lonlat_(\d{8})(\d{6})_(\d{8})(\d{6})\.nc$")
SREL_RE = re.compile(r"^ogd-surface-derived-grid(-archive|-last)?\.sreld_ch01r\.swiss\.lv95_(\d{8})000000_(\d{8})000000\.nc$")


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _get(url: str, **kw) -> requests.Response:
    for attempt in range(4):
        try:
            r = SESSION.get(url, timeout=(30, 600), **kw)
            if r.status_code < 500:
                r.raise_for_status()
                return r
        except requests.RequestException:
            if attempt == 3:
                raise
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()
    return r


def _assets(collection: str) -> dict[str, str]:
    """Every asset of every item of a STAC collection: file name -> URL."""
    out, url = {}, f"{STAC}/{collection}/items?limit=100"
    while url:
        j = _get(url).json()
        for it in j["features"]:
            for name, a in it.get("assets", {}).items():
                out[name] = a["href"]
        url = next((link["href"] for link in j.get("links", []) if link["rel"] == "next"), None)
    return out


def _days(start: dt.datetime, end: dt.datetime) -> list[dt.date]:
    d, out = start.astimezone(UTC).date(), []
    while dt.datetime.combine(d, dt.time(), UTC) < end:
        out.append(d)
        d += dt.timedelta(days=1)
    return out


def _span(a: str, b: str) -> tuple[dt.date, dt.date]:
    return dt.datetime.strptime(a, "%Y%m%d").date(), dt.datetime.strptime(b, "%Y%m%d").date()


def plan(assets: dict[str, str], days: list[dt.date]) -> dict[str, dict[str, list[dt.date]]]:
    """{product: {url: [days to read from it]}}: per product and day, the most final file that holds it."""
    rank = {"-archive": 0, "-last": 1, None: 2}
    files: dict[str, list] = {p: [] for p in (*PRODUCTS, "srel")}
    for name, href in assets.items():
        m = SAT_RE.match(name)
        if m and m.group(2) in PRODUCTS:
            files[m.group(2)].append((rank[m.group(1)], *_span(m.group(3), m.group(5)), href))
        m = SREL_RE.match(name)
        if m:
            files["srel"].append((rank[m.group(1)], *_span(m.group(2), m.group(3)), href))
    out: dict[str, dict[str, list[dt.date]]] = {}
    for p, fs in files.items():
        fs.sort()
        out[p] = {}
        for d in days:
            href = next((h for _, a, b, h in fs if a <= d <= b), None)
            if href:
                out[p].setdefault(href, []).append(d)
    return out


def stations() -> pd.DataFrame:
    s = pd.read_csv(io.BytesIO(_get(STATIONS_URL).content), sep=";", encoding="cp1252", dtype=str)
    need = ["station_abbr", "station_coordinates_wgs84_lat", "station_coordinates_wgs84_lon",
            "station_coordinates_lv95_east", "station_coordinates_lv95_north"]
    missing = [c for c in need if c not in s.columns]
    if missing or s.empty:
        raise RuntimeError(f"station list: columns {missing} missing or no rows (got {list(s.columns)})")
    out = pd.DataFrame({"station": s["station_abbr"].str.strip()})
    for col, src in (("lat", need[1]), ("lon", need[2]), ("east", need[3]), ("north", need[4])):
        out[col] = pd.to_numeric(s[src].str.strip(), errors="raise")
    if out.station.duplicated().any():
        raise RuntimeError(f"station list: duplicate abbreviations {sorted(out.station[out.station.duplicated()])}")
    return out


def _open(body: bytes, name: str):
    import netCDF4

    return netCDF4.Dataset(name, memory=body)


class BrokenFile(RuntimeError):
    """A source file whose time axis is not the one its name promises: its days are read as missing."""


def _expected(name: str) -> pd.DatetimeIndex:
    """The time steps that a file must hold, from the span in its name: every hour, or every day (SrelD)."""
    m = SAT_RE.match(name)
    if m:
        a = pd.Timestamp(dt.datetime.strptime(m.group(3) + m.group(4), "%Y%m%d%H%M%S"), tz="UTC")
        b = pd.Timestamp(dt.datetime.strptime(m.group(5) + m.group(6), "%Y%m%d%H%M%S"), tz="UTC")
        return pd.date_range(a, b, freq="h")
    m = SREL_RE.match(name)
    if m:
        a, b = _span(m.group(2), m.group(3))
        return pd.date_range(pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC"), freq="D")
    raise RuntimeError(f"{name}: not a file name of the satellite or SrelD archive")


def _times(ds, name: str) -> pd.DatetimeIndex:
    """The time axis, from units "hours since <day>" or "days since <day>" (UTC, standard calendar).

    Its steps must be distinct steps of the file's span (_expected), in order: else BrokenFile. A
    step may be missing (the archive of 2004 lacks about 200 hours)."""
    t = ds.variables["time"]
    # the base time is 00:00 except in the cfc archive of July 2015 ("hours since 2015-07-01 01:00:00")
    m = re.fullmatch(r"(hours|days) since (\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}(?::\d{2})?))?", str(t.units).strip())
    if not m or getattr(t, "calendar", "standard") not in ("standard", "gregorian", "proleptic_gregorian"):
        raise RuntimeError(f"{name}: time units {t.units!r}, calendar {getattr(t, 'calendar', None)!r}")
    base = pd.Timestamp(f"{m.group(2)} {m.group(3) or '00:00'}", tz="UTC")
    raw = np.ma.filled(np.ma.masked_invalid(np.ma.asarray(t[:], dtype="f8")), np.nan)
    bad = ~np.isfinite(raw) | (np.abs(raw) > 1e5)
    if bad.any():
        raise BrokenFile(f"{name}: {int(bad.sum())} of {raw.size} time values are missing or absurd")
    offsets = pd.to_timedelta(raw, unit={"hours": "h", "days": "D"}[m.group(1)])
    times = pd.DatetimeIndex(base + offsets).round("s")
    want = _expected(name)
    if not times.isin(want).all() or not times.is_monotonic_increasing or times.has_duplicates:
        raise BrokenFile(f"{name}: {len(times)} time steps from {times.min()} to {times.max()} are not distinct "
                         f"steps of its span in order")
    if len(times) < len(want):
        print(f"  {name}: {len(want) - len(times)} of {len(want)} time steps missing", file=sys.stderr)
    return times


def _values(ds, var: str, product: str) -> np.ndarray:
    """The variable as float64 with null (NaN) for masked, non-finite and impossible values."""
    a = np.ma.filled(np.ma.masked_invalid(ds.variables[var][:]).astype("f8"), np.nan)
    lo, hi = VALID[product]
    a[(a < lo) | (a > hi)] = np.nan
    return a


def _check_axis(vals: np.ndarray, first: float, step: float, n: int, what: str) -> None:
    want = first + step * np.arange(n)
    if vals.shape != (n,) or not np.allclose(vals, want, atol=1e-4 * abs(step)):
        raise RuntimeError(f"{what}: the grid changed (got {vals.size} values from {vals[:1]} to {vals[-1:]}, "
                           f"expected {n} from {first} by {step})")


def sat_cells(st: pd.DataFrame) -> pd.DataFrame:
    """The satellite cell of each station inside the grid: indices and cell centre."""
    k_lat = np.rint((st.lat.to_numpy() - LAT0) / STEP).astype(int)
    k_lon = np.rint((st.lon.to_numpy() - LON0) / STEP).astype(int)
    inside = (k_lat >= 0) & (k_lat < NLAT) & (k_lon >= 0) & (k_lon < NLON)
    out = st.loc[inside, ["station"]].copy()
    out["k_lat"], out["k_lon"] = k_lat[inside], k_lon[inside]
    out["cell_lat"] = np.round(LAT0 + out.k_lat * STEP, 6)
    out["cell_lon"] = np.round(LON0 + out.k_lon * STEP, 6)
    return out.reset_index(drop=True)


def sat_blocks() -> list[tuple[str, float, float, slice, slice, int]]:
    """(block, lat_min, lon_min, lat slice, lon slice, cells): the 12 x 12 cells of each block of 0.25 degree."""
    out = []
    for j in range(0, NLAT, BLOCK):
        for i in range(0, NLON, BLOCK):
            sj, si = slice(j, min(j + BLOCK, NLAT)), slice(i, min(i + BLOCK, NLON))
            n = (sj.stop - sj.start) * (si.stop - si.start)
            if n >= MIN_BLOCK_CELLS:
                la, lo = LAT0 + j * STEP, LON0 + i * STEP
                out.append((_block_id(la, lo), round(la, 4), round(lo, 4), sj, si, n))
    return out


def _block_id(lat_min: float, lon_min: float) -> str:
    return f"{lat_min:.2f}N_{lon_min:.2f}E"


def read_sat(body: bytes, name: str, product: str, days: list[dt.date], cells: pd.DataFrame,
             blocks: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One hourly file --> (station rows, block rows) of the given days, column = product."""
    with _open(body, name) as ds:
        _check_axis(np.asarray(ds.variables["lat"][:], dtype="f8"), LAT0, STEP, NLAT, f"{name} lat")
        _check_axis(np.asarray(ds.variables["lon"][:], dtype="f8"), LON0, STEP, NLON, f"{name} lon")
        var = PRODUCTS[product]
        if ds.variables[var].dimensions != ("time", "lat", "lon"):
            raise RuntimeError(f"{name}: {var} has dimensions {ds.variables[var].dimensions}")
        t = _times(ds, name)
        keep = np.isin(t.date, days)
        a = _values(ds, var, product)[keep]
        t = t[keep]
    n = len(t)
    at = pd.DataFrame({
        "station": np.repeat(cells.station.to_numpy(), n),
        "delivery_start": np.tile(t, len(cells)),
        product: a[:, cells.k_lat.to_numpy(), cells.k_lon.to_numpy()].T.ravel(),
    })
    frames = []
    for bid, _, _, sj, si, _ in blocks:
        sub = a[:, sj, si].reshape(n, -1)
        mean = sub.mean(axis=1)  # NaN when any cell is NaN
        frames.append(pd.DataFrame({"block": bid, "delivery_start": t, product: mean}))
    return at, pd.concat(frames, ignore_index=True)


def read_srel(body: bytes, name: str, days: list[dt.date], st: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One SrelD file --> (station rows, block rows) of the given days; only cells with a value."""
    with _open(body, name) as ds:
        _check_axis(np.asarray(ds.variables["E"][:], dtype="f8"), E0, 1000.0, NE, f"{name} E")
        _check_axis(np.asarray(ds.variables["N"][:], dtype="f8"), N0, 1000.0, NN, f"{name} N")
        if ds.variables["SrelD"].dimensions != ("time", "N", "E"):
            raise RuntimeError(f"{name}: SrelD has dimensions {ds.variables['SrelD'].dimensions}")
        t = _times(ds, name)
        keep = np.isin(t.date, days)
        a = _values(ds, "SrelD", "srel")[keep]
        t = t[keep]
        lat = np.asarray(ds.variables["lat"][:], dtype="f8")
        lon = np.asarray(ds.variables["lon"][:], dtype="f8")
    ie =np.rint((st.east.to_numpy() - E0) / 1000).astype(int)
    jn = np.rint((st.north.to_numpy() - N0) / 1000).astype(int)
    inside = (ie >= 0) & (ie < NE) & (jn >= 0) & (jn < NN)
    s = st[inside]
    ie, jn = ie[inside], jn[inside]
    n = len(t)
    at = pd.DataFrame({
        "station": np.repeat(s.station.to_numpy(), n),
        "delivery_start": np.tile(t, len(s)),
        "srel": a[:, jn, ie].T.ravel(),
        "cell_east": np.repeat(E0 + 1000.0 * ie, n),
        "cell_north": np.repeat(N0 + 1000.0 * jn, n),
    }).dropna(subset=["srel"])
    blat, blon = np.floor(lat * 4) / 4, np.floor(lon * 4) / 4
    frames = []
    for (la, lo) in sorted(set(zip(blat.ravel().tolist(), blon.ravel().tolist()))):
        m = (blat == la) & (blon == lo)
        sub = a[:, m]
        cnt = (~np.isnan(sub)).sum(axis=1)
        if not cnt.any():
            continue
        with np.errstate(invalid="ignore"):
            mean = np.nansum(sub, axis=1) / cnt
        f = pd.DataFrame({"block": _block_id(la, lo), "delivery_start": t, "srel": mean, "lat_min": la, "lon_min": lo,
                          "n_cells": cnt})
        frames.append(f[f.n_cells > 0])
    blocks = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return at, blocks


def fetch(start: dt.datetime, end: dt.datetime) -> dict[str, pd.DataFrame]:
    days = _days(start, end)
    st = stations()
    cells = sat_cells(st)
    blocks = sat_blocks()
    say(f"{len(days)} days; {len(st)} stations, {len(cells)} inside the satellite grid; {len(blocks)} blocks")
    assets = {**_assets(SAT), **_assets(SURF)}
    todo = plan(assets, days)
    parts_at: dict[str, list] = {p: [] for p in PRODUCTS}
    parts_bl: dict[str, list] = {p: [] for p in PRODUCTS}
    srel_at, srel_bl = [], []
    read_days: dict[str, set] = {}
    for product in todo:
        queue, done = list(todo[product].items()), set()
        read_days[product] = done
        while queue:
            href, ds_days = queue.pop(0)
            name = href.rsplit("/", 1)[-1]
            t0 = time.time()
            body = _get(href).content
            try:
                if product == "srel":
                    a, b = read_srel(body, name, ds_days, st)
                    srel_at.append(a)
                    srel_bl.append(b)
                else:
                    a, b = read_sat(body, name, product, ds_days, cells, blocks)
                    parts_at[product].append(a)
                    parts_bl[product].append(b)
            except BrokenFile as e:  # read its days from the next best files, if any
                say(f"  BROKEN, read as missing: {e}")
                assets = {k: v for k, v in assets.items() if v != href}
                queue += list(plan(assets, ds_days)[product].items())
                continue
            done.update(ds_days)
            say(f"  {name}: {len(body) / 1e6:.1f} MB, {len(ds_days)} days, {time.time() - t0:.1f} s")
        missing = [d for d in days if d not in done]
        if missing:
            say(f"  {product}: no file for {len(missing)} days ({missing[0]} .. {missing[-1]})")

    # A day gets rows only when the files of all three products were read for it: with `overwrite`,
    # a row written while a file was missing would replace a complete row. Within such a day, an
    # hour that one file lacks leaves that product null.
    complete = set.intersection(*(read_days[p] for p in PRODUCTS))

    def join(parts: dict[str, list], key: str) -> pd.DataFrame:
        if not complete:
            return pd.DataFrame()
        frames = []
        for p in PRODUCTS:
            f = pd.concat(parts[p], ignore_index=True)
            if f.duplicated([key, "delivery_start"]).any():
                raise RuntimeError(f"{p}: one hour came from two files")
            frames.append(f.set_index([key, "delivery_start"]))
        out = frames[0].join(frames[1:], how="outer").reset_index()
        return out[out.delivery_start.dt.date.isin(complete)]

    at = join(parts_at, "station")
    if not at.empty:
        at = at.merge(cells[["station", "cell_lat", "cell_lon"]], on="station")
    bl = join(parts_bl, "block")
    if not bl.empty:
        meta = pd.DataFrame([(b, la, lo, n) for b, la, lo, _, _, n in blocks],
                            columns=["block", "lat_min", "lon_min", "n_cells"])
        bl = bl.merge(meta, on="block")
    out = {
        "satellite_at_stations": _finish(at, ["station", "delivery_start", "sis", "sisdif", "cfc", "cell_lat", "cell_lon"]),
        "satellite_by_block": _finish(bl, ["block", "delivery_start", "sis", "sisdif", "cfc", "lat_min", "lon_min", "n_cells"]),
        "relative_sunshine_at_stations": _finish(pd.concat(srel_at, ignore_index=True) if srel_at else pd.DataFrame(),
                                                 ["station", "delivery_start", "srel", "cell_east", "cell_north"]),
        "relative_sunshine_by_block": _finish(pd.concat(srel_bl, ignore_index=True) if srel_bl else pd.DataFrame(),
                                              ["block", "delivery_start", "srel", "lat_min", "lon_min", "n_cells"]),
    }
    for k, v in out.items():
        say(f"{k}: {len(v):,} rows")
    return out


ROUND = {"sis": 3, "sisdif": 3, "cfc": 3, "srel": 3, "lat_min": 4, "lon_min": 4}
INTS = ("n_cells",)


def _finish(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Columns in order and types, values rounded (the files hold float32), rows in window order."""
    if df.empty:
        df = pd.DataFrame({c: pd.Series(dtype="float64") for c in cols})
        for c in cols:
            if c in ("station", "block"):
                df[c] = df[c].astype("object")
            elif c == "delivery_start":
                df[c] = pd.Series(dtype="datetime64[ns, UTC]")
            elif c in INTS:
                df[c] = df[c].astype("int64")
        return df
    df = df[cols].copy()
    for c, nd in ROUND.items():
        if c in df:
            df[c] = df[c].astype("float64").round(nd)
    for c in INTS:
        if c in df:
            df[c] = df[c].astype("int64")
    return df.sort_values([cols[1], cols[0]], ignore_index=True)


if __name__ == "__main__":  # a short look by hand: uv run --script fetch.py 2026-11-10 2026-11-12
    a = dt.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=UTC)
    b = dt.datetime.fromisoformat(sys.argv[2]).replace(tzinfo=UTC)
    for name, df in fetch(a, b).items():
        print(name, df.shape)
        print(df.head(3).to_string())
