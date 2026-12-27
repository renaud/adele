# /// script
# requires-python = ">=3.12"
# dependencies = ["netCDF4>=1.7", "numpy>=2", "pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch aerosol series of Davos and Jungfraujoch from EBAS (NILU, WMO World Data Centre for
Aerosol): the aerosol optical depth of the GAW-PFR sun photometers of PMOD/WRC (table aod), and
at Jungfraujoch the light scattering of the PSI nephelometers (table scattering) and the light
absorption of the PSI aethalometer AE33 (table absorption). One row per instrument, level,
wavelength and hour.

Route: the THREDDS catalog https://thredds.nilu.no/thredds/catalog/ebas/catalog.xml lists every
EBAS file (one netCDF per station, instrument, period and revision); the files are read through
OPeNDAP (https://thredds.nilu.no/thredds/dodsC/ebas/<name>), so only the hours of the window move.

Measured 2026-11-16 (WP5.8; scratch_nosync/tools/ebas_dap.py):

- The catalog: 7.1 MB, 14,126 files. A file name holds the station, the start, the revision date,
  the instrument type, the period and resolution codes, the lab and instrument name, the method
  and the level, e.g. CH0001G.20150101000000.20260528092427.nephelometer...11y.1h.
  CH02L_TSI_3563_JFJ_dry.CH02L_Neph_3563.lev2.nc. A revision is a new file name.
- The near-real-time files (level 1.5, `_NRT`) of 2026 are rewritten and renamed every few hours:
  the AE33 file of revision 12:10 UTC was gone at 16:30 UTC, replaced by one of 15:10 UTC with
  data up to 15:00 UTC. So the catalog is read at each fetch, and read again when a file is gone.
- Each file: `<component>_amean` (Wavelength, time), its flags `<component>_amean_qc`
  (Wavelength, n, time), integer EBAS flag codes with 0 for none; `time_bnds` in days since
  1900-01-01 UTC (global attribute timezone = UTC); `time` is the middle of the bounds.
  Components: aerosol_optical_depth (PFR; also _median, _stddev and sample_count),
  aerosol_light_scattering_coefficient and aerosol_light_backscattering_coefficient
  (nephelometer, 1/Mm at 0 degC and 1013.25 hPa), aerosol_absorption_coefficient (AE33, 1/Mm).
- PFR bins: 59 minutes from hh:30 (2016-01-01 08:30 to 09:29) in the older files, Davos to 2021
  and Jungfraujoch to 2016; whole hours in the later files (Davos from 2022, Jungfraujoch from
  2017-03): kept as delivery_start and a resolution PT59M or PT1H per row.
- PFR wavelengths: the exact values differ per file (367.5 to 368.6, 411.4 to 412.7, 499.7 to
  501.7, 861.6 to 863.4 nm): the key holds the nominal 368, 412, 500, 862, and wavelength_exact
  the file's value. AE33: 520 nm in level 2, 525 nm in level 1.5 (kept as given, rounded to 1 nm).
- Gaps (swissgrid project): no Davos PFR file for 2020, no Jungfraujoch PFR row in 2019, no AE33
  level 2 for 2019 and 2020. A new nephelometer (NE300) has near-real-time data from 2026-10-19
  next to the TSI 3563.
- Zeros: the PFR metadata call a zero or negative AOD "physically impossible" (detection limit
  0.001), yet the files hold zeros (93 to 145 per wavelength): kept as served.

Which files: the patterns in FILES (level 2 and level 1.5 of each instrument). Files that overlap
for one instrument and level: the latest revision wins for each hour. 18 files match (2026-11-16):
11 PFR (Davos 2004-2025, Jungfraujoch 2014-2025), 5 nephelometer (TSI 3563 level 2 from 2010, its
level 1.5 of 2026, the NE300's level 1.5), 2 AE33. Left out: the TSI file of 2001-2012 (another
variable layout, no method in its name), so the TSI level 2 starts in 2010, and its file of
2010-2013 holds no hour of 2011 and 2012; the PFR files without level 2 (Jungfraujoch 1999-2014),
the two PFR files at 12 h and 2 h resolution (2015), the AE31, MAAP and Aurora 3000.

Backfill of 2004 to 2026-11-16 (2026-11-16): 1,022,364 rows in 23 windows. Every hour and value
of the swissgrid project's tables (built from the same files on 2026-10-31/11-01) is here: AOD at
500 nm 19,141 hours, scattering at 550 nm 90,179, absorption at 520/525 and 880 nm 79,654 each;
largest difference 3e-5 (that project stored float32); PFR hours of 2014-2025 19,201 in both.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import time

import numpy as np
import pandas as pd
import requests

CATALOG = "https://thredds.nilu.no/thredds/catalog/ebas/catalog.xml"
DAP = "https://thredds.nilu.no/thredds/dodsC/ebas/"
STATIONS = {"CH0006C": "Davos", "CH0001G": "Jungfraujoch"}
NAME = r"^(?P<station>CH000[16][CG])\.(?P<start>\d{14})\.(?P<revision>\d{14})\."
FILES = {
    "aod": re.compile(NAME + r"sun_tracking_filter_radiometer\.[a-z_]*\.aerosol\.\w+\.1h\."
                      r"CH04L_(?P<instrument>PMOD-WRC_PFR-N_(?:DAV|JFJ)(?:_\d+)?)\.CH04L_optical_transmission\."
                      r"lev(?P<level>2)\.nc$"),
    "scattering": re.compile(NAME + r"nephelometer\.\.\.\w+\.1h\."
                             r"CH02L_(?P<instrument>TSI_3563_JFJ_dry|ne300_jfj)(?:_NRT)?\.CH02L_(?:Neph_3563|ne300)\."
                             r"lev(?P<level>2|1\.5)\.nc$"),
    "absorption": re.compile(NAME + r"filter_absorption_photometer\.[a-z_]*\.[a-z_]*\.\w+\.1h\."
                             r"CH02L_(?P<instrument>Magee_AE33_JFJ)(?:_NRT)?\.CH02L_aethalometer_ae33(?:_ECACv1)?\."
                             r"lev(?P<level>2|1\.5)\.nc$"),
}
COMPONENTS = {  # table: {column: EBAS variable}; the first column decides whether a row exists
    "aod": {"aod": "aerosol_optical_depth_amean", "aod_median": "aerosol_optical_depth_median",
            "aod_stddev": "aerosol_optical_depth_stddev", "samples": "sample_count"},
    "scattering": {"scattering": "aerosol_light_scattering_coefficient_amean",
                   "backscattering": "aerosol_light_backscattering_coefficient_amean"},
    "absorption": {"absorption": "aerosol_absorption_coefficient_amean"},
}
PFR_NOMINAL = (368, 412, 500, 862)
DUST = 410  # EBAS flag "Sahara dust event"
EPOCH = pd.Timestamp("1900-01-01", tz="UTC")
UTC = dt.timezone.utc
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "adele-fetch/1 (open data)"


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def catalog() -> list[str]:
    for attempt in range(4):
        try:
            r = SESSION.get(CATALOG, timeout=(30, 300))
            if r.status_code < 500:
                r.raise_for_status()
                break
        except requests.RequestException:
            if attempt == 3:
                raise
        time.sleep(10 * (attempt + 1))
    else:
        r.raise_for_status()
    names = re.findall(r'<dataset name="([^"]+\.nc)"', r.text)
    if len(names) < 1000:
        raise RuntimeError(f"the EBAS catalog lists only {len(names)} files")
    return names


def select(names: list[str]) -> list[dict]:
    out = []
    for n in names:
        for table, rx in FILES.items():
            m = rx.match(n)
            if m:
                out.append({"table": table, "name": n, **m.groupdict()})
    return out


def _open(name: str):
    import netCDF4

    return netCDF4.Dataset(DAP + name)


def _bounds(ds) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    if ds.variables["time"].units != "days since 1900-01-01 00:00:00 UTC":
        raise RuntimeError(f"time units {ds.variables['time'].units!r}")
    b = np.asarray(ds.variables["time_bnds"][:], dtype="f8")
    s = (EPOCH + pd.to_timedelta(b[:, 0] * 86400, unit="s")).round("s")
    e = (EPOCH + pd.to_timedelta(b[:, 1] * 86400, unit="s")).round("s")
    return pd.DatetimeIndex(s), pd.DatetimeIndex(e)


def _flags(ds, var: str, wl: int, idx: np.ndarray) -> list:
    """The EBAS flag codes of one wavelength at the given times, as sorted text ('' for none)."""
    qc = ds.variables.get(var + "_qc")
    if qc is None:
        return [None] * len(idx)
    if qc.dimensions[0] != "Wavelength" or qc.dimensions[-1] != "time":
        raise RuntimeError(f"{var}_qc has dimensions {qc.dimensions}")
    a = np.ma.filled(qc[wl, :, idx[0]:idx[-1] + 1], 0)[:, idx - idx[0]]  # (n flags, times)
    return [",".join(str(c) for c in sorted(set(col[col != 0].tolist()))) for col in a.T]


def read(f: dict, start: dt.datetime, end: dt.datetime) -> pd.DataFrame:
    """The rows of one file in [start, end)."""
    table = f["table"]
    with _open(f["name"]) as ds:
        if ds.getncattr("timezone") != "UTC":
            raise RuntimeError(f"{f['name']}: timezone {ds.getncattr('timezone')!r}")
        s, e = _bounds(ds)
        idx = np.flatnonzero((s >= start) & (s < end))
        if not len(idx):
            return pd.DataFrame()
        wls = np.asarray(ds.variables["Wavelength"][:], dtype="f8")
        cols = COMPONENTS[table]
        main = cols[next(iter(cols))]
        if main not in ds.variables:
            raise RuntimeError(f"{f['name']}: no variable {main}")
        frames = []
        for w, wl in enumerate(wls):
            part = {"delivery_start": s[idx], "_end": e[idx]}
            for col, var in cols.items():
                if var in ds.variables:
                    v = ds.variables[var]
                    if v.dimensions != ("Wavelength", "time"):
                        raise RuntimeError(f"{f['name']}: {var} has dimensions {v.dimensions}")
                    part[col] = np.ma.filled(v[w, idx[0]:idx[-1] + 1].astype("f8"), np.nan)[idx - idx[0]]
                else:
                    part[col] = np.full(len(idx), np.nan)
            part["flags"] = _flags(ds, main, w, idx)
            df = pd.DataFrame(part)
            if table == "aod":
                nominal = min(PFR_NOMINAL, key=lambda n: abs(n - wl))
                if abs(nominal - wl) > 3:
                    raise RuntimeError(f"{f['name']}: wavelength {wl} nm is not near {PFR_NOMINAL}")
                df["wavelength"], df["wavelength_exact"] = nominal, round(float(wl), 2)
            else:
                df["wavelength"] = int(round(wl))
            frames.append(df[df[next(iter(cols))].notna()])
    df = pd.concat(frames, ignore_index=True)
    df["station"] = STATIONS[f["station"]]
    df["instrument"] = f["instrument"]
    df["level"] = f["level"]
    df["_revision"] = f["revision"]
    minutes = ((df["_end"] - df["delivery_start"]).dt.total_seconds() / 60).round().astype(int)
    if not minutes.isin([59, 60]).all():
        raise RuntimeError(f"{f['name']}: intervals of {sorted(set(minutes))} minutes")
    df["resolution"] = np.where(minutes == 60, "PT1H", "PT59M")
    if table != "aod":
        df["sahara_dust_flag"] = df["flags"].map(lambda t: str(DUST) in (t or "").split(","))
    return df


KEYS = {"aod": ["station", "instrument", "wavelength", "delivery_start"],
        "scattering": ["station", "instrument", "level", "wavelength", "delivery_start"],
        "absorption": ["station", "instrument", "level", "wavelength", "delivery_start"]}
COLUMNS = {
    "aod": ["station", "instrument", "wavelength", "delivery_start", "resolution", "aod", "aod_median", "aod_stddev",
            "samples", "wavelength_exact", "flags"],
    "scattering": ["station", "instrument", "level", "wavelength", "delivery_start", "resolution", "scattering",
                   "backscattering", "flags", "sahara_dust_flag"],
    "absorption": ["station", "instrument", "level", "wavelength", "delivery_start", "resolution", "absorption",
                   "flags", "sahara_dust_flag"],
}


def fetch(start: dt.datetime, end: dt.datetime) -> dict[str, pd.DataFrame]:
    files = select(catalog())
    say(f"{len(files)} EBAS files match: " + ", ".join(f"{t} {sum(f['table'] == t for f in files)}" for t in FILES))
    parts: dict[str, list] = {t: [] for t in FILES}
    for f in files:
        if dt.datetime.strptime(f["start"], "%Y%m%d%H%M%S").replace(tzinfo=UTC) >= end:
            continue
        t0 = time.time()
        try:
            df = read(f, start, end)
        except OSError:  # a near-real-time file renamed since the catalog was read
            again = {g["name"] for g in select(catalog())}
            if f["name"] in again:
                raise
            new = [g for g in select(catalog()) if g["table"] == f["table"] and g["instrument"] == f["instrument"]
                   and g["level"] == f["level"] and g["start"] == f["start"]]
            if len(new) != 1:
                raise RuntimeError(f"{f['name']} is gone and no single file replaces it ({len(new)})") from None
            say(f"  {f['name']} is gone, reading {new[0]['name']}")
            df = read(new[0], start, end)
        parts[f["table"]].append(df)
        say(f"  {f['name']}: {len(df):,} rows, {time.time() - t0:.1f} s")
    out = {}
    for table, ps in parts.items():
        df = pd.concat([p for p in ps if len(p)], ignore_index=True) if any(len(p) for p in ps) else pd.DataFrame()
        if df.empty:
            df = pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS[table]})
            df["delivery_start"] = pd.Series(dtype="datetime64[ns, UTC]")
            for c in ("aod", "aod_median", "aod_stddev", "samples", "wavelength_exact", "scattering",
                      "backscattering", "absorption"):
                if c in df:
                    df[c] = pd.Series(dtype="float64")
            df["wavelength"] = pd.Series(dtype="int64")
            if "sahara_dust_flag" in df:
                df["sahara_dust_flag"] = pd.Series(dtype="bool")
            out[table] = df[COLUMNS[table]]
            continue
        before = len(df)
        df = df.sort_values("_revision").drop_duplicates(KEYS[table], keep="last")
        if len(df) < before:
            say(f"  {table}: {before - len(df):,} rows of older revisions dropped (files overlap)")
        df["wavelength"] = df["wavelength"].astype("int64")
        out[table] = df[COLUMNS[table]].sort_values(KEYS[table][-1:] + KEYS[table][:-1], ignore_index=True)
        say(f"{table}: {len(out[table]):,} rows")
    return out


if __name__ == "__main__":  # a short look by hand: uv run --script fetch.py 2026-11-10 2026-11-12
    a = dt.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=UTC)
    b = dt.datetime.fromisoformat(sys.argv[2]).replace(tzinfo=UTC)
    for name, df in fetch(a, b).items():
        print(name, df.shape)
        print(df.head(4).to_string())
        if len(df):
            print(df.groupby(["station", "instrument", *(["level"] if "level" in df else []), "wavelength"]).size())
