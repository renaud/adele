# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch AERONET (NASA GSFC) version 3 direct-sun points at the Swiss sites: aerosol optical
depth (AOD) and its spectral deconvolution into fine and coarse mode (SDA), levels 1.5 and 2.0.
Two tables: aod and sda, one row per site, level and instant of measurement.

Service: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3 (help page
https://aeronet.gsfc.nasa.gov/print_web_data_help_v3.html): site=<name>, year/month/day and
year2/month2/day2 (the days), hour/hour2, one product flag (AOD15, AOD20, SDA15, SDA20), AVG=10
(every point), if_no_html=1. No key.

Measured (swissgrid project, code/datasets/fetch_aerosol.py and data/aerosol/README.md,
2026-10-31 and 2026-11-01; again here on 2026-11-16, WP5.8):

- An answer: 5 header lines (title, version, level, a sentence on the level, the PI), one line of
  column names, then one comma-separated line per point. Date "dd:mm:yyyy", time "hh:mm:ss".
  Missing = -999 (written -999.000000 or -999.). An answer without data has no column line.
- Stamps are UTC instants: the solar zenith angle in each point matches the one computed from
  the stamp read as UTC to a median of 0.2 degrees; one hour off gives 7 to 8 degrees.
- A request for some days may return a day more on each side: rows outside the window are left
  to the server's filter, and a duplicate (site, level, instant) fails the fetch.
- 22 AOD wavelengths are columns of the AOD answer; these sites measure 340, 380, 440, 500, 675,
  870, 1020 and 1640 nm. A value at any other wavelength fails the fetch (a new instrument: the
  schema must change by hand).
- `Last_Date_Processed` (AOD) and `Last_Processing_Date` (SDA) are the day of AERONET's last
  processing; they are not kept, so that a reprocessing without a change of value changes no row.
- Level 2.0 needs the instrument's calibration after its field period: it ends 2025-10-18 at
  Davos and 2025-03-10 at Payerne (2026-11-01), 13 to 20 months back. Laegeren: level 2.0 only
  up to 2014-10-24 (the swissgrid project asked only from 2015 and found none).
- Backfill of 2001-07 to 2026-11-15 (2026-11-16): 530,498 AOD and 525,120 SDA points; from 2015
  to 2026-10 exactly the swissgrid project's counts (402,135 AOD, 398,899 SDA points).
- Two answers 15 days apart (the swissgrid project's of 2026-11-01, mine of 2026-11-16) for 2025
  and 2026: no point removed; level 1.5 AOD changed in every column for the last one or two days
  before the older answer (247 points at Davos on 2026-10-29/30, 12 at Payerne on 2026-10-31);
  the SDA of level 1.5 grew by a month (to 2026-10-18); 2025 unchanged at both levels.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import sys
import time

import pandas as pd
import requests

URL = "https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3"
# Sites: AERONET name -> first day of data at that site (aeronet_locations_v3.txt, site pages, 2026-10-31).
SITES = {"Davos": "2001-07-21", "Payerne": "2018-09-26", "Laegeren": "2003-08-13", "Eriswil_TROPOS": "2022-12-18"}
PRODUCTS = {"AOD15": ("aod", "1.5"), "AOD20": ("aod", "2.0"), "SDA15": ("sda", "1.5"), "SDA20": ("sda", "2.0")}
WAVELENGTHS = (340, 380, 440, 500, 675, 870, 1020, 1640)
AOD_COLS = {
    **{f"AOD_{w}nm": f"aod_{w}" for w in WAVELENGTHS},
    "Precipitable_Water(cm)": "precipitable_water",
    "440-870_Angstrom_Exponent": "ae_440_870",
    "380-500_Angstrom_Exponent": "ae_380_500",
    "440-675_Angstrom_Exponent": "ae_440_675",
    "500-870_Angstrom_Exponent": "ae_500_870",
    "340-440_Angstrom_Exponent": "ae_340_440",
    "Solar_Zenith_Angle(Degrees)": "solar_zenith_angle",
    "Optical_Air_Mass": "air_mass",
    "AERONET_Instrument_Number": "instrument",
}
SDA_COLS = {
    "Total_AOD_500nm[tau_a]": "total_aod_500",
    "Fine_Mode_AOD_500nm[tau_f]": "fine_aod_500",
    "Coarse_Mode_AOD_500nm[tau_c]": "coarse_aod_500",
    "FineModeFraction_500nm[eta]": "fine_mode_fraction_500",
    "2nd_Order_Reg_Fit_Error-Total_AOD_500nm[regression_dtau_a]": "fit_error_total_aod_500",
    "RMSE_Fine_Mode_AOD_500nm[Dtau_f]": "rmse_fine_aod_500",
    "RMSE_Coarse_Mode_AOD_500nm[Dtau_c]": "rmse_coarse_aod_500",
    "RMSE_FineModeFraction_500nm[Deta]": "rmse_fine_mode_fraction_500",
    "Angstrom_Exponent(AE)-Total_500nm[alpha]": "ae_total_500",
    "dAE/dln(wavelength)-Total_500nm[alphap]": "ae_total_curvature_500",
    "AE-Fine_Mode_500nm[alpha_f]": "ae_fine_500",
    "dAE/dln(wavelength)-Fine_Mode_500nm[alphap_f]": "ae_fine_curvature_500",
    "Solar_Zenith_Angle(Degrees)": "solar_zenith_angle",
    "Air_Mass": "air_mass",
    "AERONET_Instrument_Number": "instrument",
}
UTC = dt.timezone.utc
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "adele-fetch/1 (open data)"


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _get(params: dict) -> str:
    for attempt in range(4):
        try:
            r = SESSION.get(URL, params=params, timeout=(30, 600))
            if r.status_code < 500:
                r.raise_for_status()
                return r.content.decode("latin-1")
        except requests.RequestException:
            if attempt == 3:
                raise
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()
    return ""


def parse(text: str, site: str, product: str) -> pd.DataFrame:
    """One answer --> the rows of one table (aod or sda), columns renamed, -999 as null."""
    table, level = PRODUCTS[product]
    cols = AOD_COLS if table == "aod" else SDA_COLS
    lines = text.splitlines()
    head = next((i for i, ln in enumerate(lines) if ln.startswith("AERONET_Site,")), None)
    if head is None:
        if "AERONET" not in text[:200]:
            raise RuntimeError(f"{site} {product}: not an AERONET answer: {text[:200]!r}")
        return _empty(table)
    names, seen = [], {}
    for c in (c.strip() for c in lines[head].split(",")):  # "AOD_Empty" and its kin come 5 times
        seen[c] = seen.get(c, 0) + 1
        names.append(c if seen[c] == 1 else f"{c}#{seen[c]}")
    df = pd.read_csv(io.StringIO("\n".join(lines[head + 1:])), header=None, names=names, dtype=str,
                     keep_default_na=False)
    if df.empty:
        return _empty(table)
    if (df["AERONET_Site"] != site).any():
        raise RuntimeError(f"{site} {product}: rows of another site {sorted(set(df['AERONET_Site']) - {site})}")
    want_level = {"1.5": "lev15", "2.0": "lev20"}[level]
    if (df["Data_Quality_Level"] != want_level).any():
        raise RuntimeError(f"{site} {product}: levels {sorted(set(df['Data_Quality_Level']))}, expected {want_level}")
    if table == "sda" and (df["Measurement_Type(solar or lunar)"] != "solar").any():
        raise RuntimeError(f"{site} {product}: measurement types {sorted(set(df['Measurement_Type(solar or lunar)']))}")
    if table == "aod":
        other = [c for c in names if re.fullmatch(r"AOD_\d+nm", c) and c not in cols]
        used = [c for c in other if (pd.to_numeric(df[c]) != -999).any()]
        if used:
            raise RuntimeError(f"{site} {product}: values at wavelengths not in the schema: {used}")
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise RuntimeError(f"{site} {product}: columns missing from the answer: {missing}")
    date_col = next(c for c in names if "dd:mm:yyyy" in c)
    time_col = next(c for c in names if "hh:mm:ss" in c)
    out = pd.DataFrame({
        "site": site,
        "level": level,
        "valid_at": pd.to_datetime(df[date_col] + " " + df[time_col], format="%d:%m:%Y %H:%M:%S", utc=True),
    })
    for src, dst in cols.items():
        v = pd.to_numeric(df[src], errors="raise").astype("float64")
        out[dst] = v.where(v != -999)
    out["instrument"] = out["instrument"].astype("Int64")
    return out


def _empty(table: str) -> pd.DataFrame:
    cols = AOD_COLS if table == "aod" else SDA_COLS
    df = pd.DataFrame({"site": pd.Series(dtype="object"), "level": pd.Series(dtype="object"),
                       "valid_at": pd.Series(dtype="datetime64[ns, UTC]")})
    for dst in cols.values():
        df[dst] = pd.Series(dtype="Int64" if dst == "instrument" else "float64")
    return df


def fetch(start: dt.datetime, end: dt.datetime) -> dict[str, pd.DataFrame]:
    first, last = start.astimezone(UTC).date(), (end.astimezone(UTC) - dt.timedelta(microseconds=1)).date()
    out = {"aod": [], "sda": []}
    for site, since in SITES.items():
        a = max(first, dt.date.fromisoformat(since))
        if a > last:
            continue
        for product in PRODUCTS:
            # one request per calendar year: the answers of a whole site history are large (12 MB a year)
            for y in range(a.year, last.year + 1):
                d0, d1 = max(a, dt.date(y, 1, 1)), min(last, dt.date(y, 12, 31))
                params = {"site": site, "year": d0.year, "month": d0.month, "day": d0.day,
                          "year2": d1.year, "month2": d1.month, "day2": d1.day, "hour": 0, "hour2": 23,
                          product: 1, "AVG": 10, "if_no_html": 1}
                t0 = time.time()
                text = _get(params)
                df = parse(text, site, product)
                out[PRODUCTS[product][0]].append(df)
                say(f"  {site} {product} {d0}..{d1}: {len(text) / 1e6:.2f} MB, {len(df):,} points, {time.time() - t0:.1f} s")
    res = {}
    for table, parts in out.items():
        df = pd.concat(parts, ignore_index=True) if parts else _empty(table)
        df = df[(df.valid_at >= start) & (df.valid_at < end)]
        dup = df.duplicated(["site", "level", "valid_at"], keep=False)
        if dup.any():
            raise RuntimeError(f"{table}: {int(dup.sum())} rows share a (site, level, valid_at), "
                               f"e.g. {df[dup].head(4)[['site', 'level', 'valid_at']].to_dict('records')}")
        res[table] = df.sort_values(["valid_at", "site", "level"], ignore_index=True)
        say(f"{table}: {len(df):,} rows")
    return res


if __name__ == "__main__":  # a short look by hand: uv run --script fetch.py 2026-11-01 2026-11-05
    a = dt.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=UTC)
    b = dt.datetime.fromisoformat(sys.argv[2]).replace(tzinfo=UTC)
    for name, df in fetch(a, b).items():
        print(name, df.shape)
        print(df.head(3).to_string())
