# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch the seven year-round North Atlantic-European weather regimes of Grams et al. (2017),
updated to ERA5 (Hauser et al. 2024, Grams 2026): the regime of each 3-hourly step from
1950-01-11, and the seven regime indices.

Draft by Claude, 2026-11-16 (WP5.9). Facts measured before by the swissgrid project
(`swissgrid_project/data/weather_types/README.md`, V1.3) and on 2026-11-16:

- Zenodo, concept record 17080145, "Year-round North Atlantic-European Weather Regimes in ERA5
  reanalysis", curator Christian M. Grams, CC BY 4.0. Each release is a new record with a new
  URL: V1.0 and V1.1 (17080146, 18154492; data to 2025-07-26 21 UTC), V1.2 (data to 2026-02-01
  21 UTC), V1.3 (21468336, 2026-07-20, data to 2026-07-04 21 UTC). The Readme: "it is planned to
  continously update the data irregularly at least once per year" and "Future updates will
  ensure full backward compatibility". So `fetch` follows the latest release (the `latest` link
  of the record API) instead of pinning a URL, checks the md5 that Zenodo gives, and fails when
  the zip does not hold the two text files below.
- `wr_data_package_V<version>.zip` (31.7 MB for V1.3) holds `wr_data/WR_LCattribution.txt`
  (hours since 1979-01-01 00 UTC, YYYYMMDD_HH, EOF attribution, regime of the maximum index,
  life-cycle attribution) and `wr_data/WRI_projections.txt` (hours, YYYYMMDD_HH, the seven
  indices IWR in the order AT ZO ScTr AR EuBL ScBL GL). Classes 0-7: no AT ZO ScTr AR EuBL ScBL
  GL. The Readme says of the life-cycle attribution: "USE THIS FOR MOST PURPOSES".
- The EOF attribution exists only for 1979-01-11 to 2019-12-31 and only at 00, 06, 12 and 18
  UTC ("other times are 0"): those zeros are stored as null, not as "no regime".
- Every step is 3 hours, no gap, no null (V1.3: 223,472 steps, 1950-01-11 00 to 2026-07-04 21
  UTC). The hour count and the date agree on every row; `fetch` fails on a row where they don't.
- V1.1 (data to 2025-07-26 21 UTC) against V1.3, 2026-11-16 (`scratch_nosync/grams_compare.py`
  of WP5.9): on the 220,728 common steps the seven indices, the EOF attribution and the regime
  of the maximum index are identical; the life-cycle regime differs on 29 steps, all in the
  last 3.6 days of V1.1 (2025-07-23 09 to 07-26 21 UTC): a life cycle is recognised only once
  it has lasted, so the end of a release is provisional.

The zip is downloaded whole at each call; the steps whose time falls in [start, end) are
returned.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import re
import time
import zipfile

import pandas as pd
import requests

RECORD = "https://zenodo.org/api/records/21468336"  # V1.3; its `latest` link gives the newest release
REGIMES = ["no", "AT", "ZO", "ScTr", "AR", "EuBL", "ScBL", "GL"]  # the data index 0-7 of the text files
IWR = [f"iwr_{r.lower()}" for r in REGIMES[1:]]
UTC = dt.timezone.utc
EPOCH = dt.datetime(1979, 1, 1, tzinfo=UTC)
TIMEOUT_S = 120
ATTEMPTS = 4
ROW = re.compile(r"^\s*(-?\d+)\s+(\d{8})_(\d{2})\s+(.*?)\s*$")


def _get(session: requests.Session, url: str, timeout: int = TIMEOUT_S) -> requests.Response:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code == 200:
                return r
            err = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            err = type(e).__name__
        if attempt < ATTEMPTS:
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"{url}: {err} after {ATTEMPTS} attempts")


def latest_zip(session: requests.Session) -> tuple[str, bytes]:
    """The version and the bytes of the data package of the latest release."""
    rec = _get(session, RECORD).json()
    latest = rec.get("links", {}).get("latest")
    if latest:
        rec = _get(session, latest).json()
    files = [f for f in rec.get("files", []) if re.fullmatch(r"wr_data_package_V[\d.]+\.zip", f.get("key", ""))]
    if len(files) != 1:
        raise RuntimeError(f"Zenodo record {rec.get('id')}: expected one wr_data_package_V*.zip, found "
                           f"{[f.get('key') for f in rec.get('files', [])]}")
    f = files[0]
    body = _get(session, f["links"]["self"], timeout=600).content
    md5 = "md5:" + hashlib.md5(body).hexdigest()
    if md5 != f.get("checksum"):
        raise RuntimeError(f"{f['key']}: {md5} differs from Zenodo's {f.get('checksum')}")
    return rec.get("metadata", {}).get("version", "?"), body


def _rows(text: str, n_values: int, what: str) -> list[tuple[dt.datetime, list[str]]]:
    out = []
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        t = dt.datetime.strptime(m.group(2) + m.group(3), "%Y%m%d%H").replace(tzinfo=UTC)
        if EPOCH + dt.timedelta(hours=int(m.group(1))) != t:
            raise ValueError(f"{what}: the hour count {m.group(1)} does not give {m.group(2)}_{m.group(3)}")
        values = m.group(4).split()
        if len(values) != n_values:
            raise ValueError(f"{what} {m.group(2)}_{m.group(3)}: {len(values)} values, expected {n_values}")
        out.append((t, values))
    if not out:
        raise ValueError(f"{what}: no data row")
    return out


def parse(lc_text: str, iwr_text: str) -> pd.DataFrame:
    """One row per 3-hourly step: the three attributions as regime names, the seven indices."""
    def name(i: str, null_zero: bool = False) -> str | None:
        k = int(i)
        if not 0 <= k <= 7:
            raise ValueError(f"regime index {k} outside 0-7")
        return None if (null_zero and k == 0) else REGIMES[k]

    lc = pd.DataFrame([(t, name(v[2]), name(v[1]), name(v[0], null_zero=True))
                       for t, v in _rows(lc_text, 3, "WR_LCattribution.txt")],
                      columns=["valid_at", "regime", "regime_max_index", "regime_eof"])
    iw = pd.DataFrame([(t, *map(float, v)) for t, v in _rows(iwr_text, 7, "WRI_projections.txt")],
                      columns=["valid_at", *IWR])
    if lc["regime_max_index"].eq("no").any():
        raise ValueError("WR_LCattribution.txt: the regime of the maximum index is 0 on some rows")
    df = lc.merge(iw, on="valid_at", how="outer", validate="one_to_one", indicator=True)
    if (df["_merge"] != "both").any():
        raise ValueError(f"the two files cover different steps: {int((df['_merge'] != 'both').sum())} steps in one only")
    df = df.drop(columns="_merge").sort_values("valid_at").reset_index(drop=True)
    step = df["valid_at"].diff().dropna()
    if not step.eq(pd.Timedelta(hours=3)).all():
        raise ValueError("the steps are not every 3 hours")
    return df


def parse_zip(body: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = z.namelist()

        def member(suffix: str) -> str:
            found = [n for n in names if n.endswith("wr_data/" + suffix)]
            if len(found) != 1:
                raise ValueError(f"the zip holds {len(found)} files wr_data/{suffix}")
            return z.read(found[0]).decode("utf-8", "replace")

        return parse(member("WR_LCattribution.txt"), member("WRI_projections.txt"))


def fetch(start: dt.datetime, end: dt.datetime) -> pd.DataFrame:
    s = requests.Session()
    s.headers["User-Agent"] = "adele (dataset fetch)"
    _, body = latest_zip(s)
    df = parse_zip(body)
    keep = (df["valid_at"] >= pd.Timestamp(start)) & (df["valid_at"] < pd.Timestamp(end))
    return df[keep].reset_index(drop=True)
