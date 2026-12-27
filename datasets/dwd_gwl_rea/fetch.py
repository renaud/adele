# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch GWL-REA, DWD's objective catalogue of Hess-Brezowsky Grosswetterlagen computed from the
ERA5 reanalysis (v1.6, DOI 10.5676/DWD/GWL-REA_V1.6_ERA5_GLP): one of 30 classes per day from
1940-01-01.

Draft by Claude, 2026-11-16 (WP5.9). Facts measured before by the swissgrid project
(`swissgrid_project/data/weather_types/README.md`, file of 2026-10-31) and on 2026-11-16:

- One CSV with the whole history, `GWL-REA_v1.6_ERA5_GLP_catalogue.csv` (544,642 bytes, last
  modified 2026-10-22 09:05 UTC), lines `YYYY-MM-DD;number;abbreviation`, no header, 1940-01-01
  to 2026-06-30, no gap. DWD rewrites it in place: "New data is added to the dataset on a
  quarterly basis. The DOI remains unchanged." and "On October 22, 2026, the dataset was extended
  to include the months from January to June 2026" (description PDF, edited 2026-10-23).
- The 30 classes and their German and English names are in `..._description.csv` (unchanged
  since 2026-05-29); they are declared in datapackage.yaml. The numbers differ from those of the
  Hess-Brezowsky catalogue from 10 on (BM is split into BMa and BMz), so only the abbreviation is
  kept: a join on numbers would pair different classes.
- The catalogue is low-pass filtered to a minimum duration of three days (description), so the
  last days of a release can change when the next quarter is added.
- The description states neither the hour of the input fields nor the zone of the day. ERA5 is
  in UTC: the day is assumed to be the UTC day (D26: the author writes the most likely zone).
- The parent folder `GWL-REA/` lists only `v1.6/` on 2026-11-16. A newer version is a new
  method with a new DOI, not an extension: `download` fails when the folder lists one, so that a
  person reads its description before adele follows it.

The file overwrites itself, so each answer that differs from the last is kept (adele.raw: keep,
D33). `download` yields the CSV; `parse` returns every day, and the server keeps the days that
overlap the window.
"""
from __future__ import annotations

import datetime as dt
import re
import time

import pandas as pd
import requests

ROOT = "https://opendata.dwd.de/climate_environment/CDC/event_catalogues/europe/weather_types/GWL-REA/"
VERSION = "v1.6"
NAME = f"GWL-REA_{VERSION}_ERA5_GLP_catalogue.csv"
URL = f"{ROOT}{VERSION}/historical/{NAME}"
TIMEOUT_S = 120
ATTEMPTS = 4
# number --> abbreviation, from GWL-REA_v1.6_ERA5_GLP_description.csv
CLASSES = ["Wa", "Wz", "Ws", "Ww", "SWa", "SWz", "NWa", "NWz", "HM", "BMa", "BMz", "TM", "Na", "Nz", "HNa", "HNz",
           "HB", "TrM", "NEa", "NEz", "HFa", "HFz", "HNFa", "HNFz", "SEa", "SEz", "Sa", "Sz", "TB", "TrW"]
LINE = re.compile(r"^(\d{4}-\d{2}-\d{2});\s*(\d{1,2});\s*([A-Za-z]+)\s*$")


def _get(url: str) -> bytes:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            r = requests.get(url, timeout=TIMEOUT_S, headers={"User-Agent": "adele (dataset fetch)"})
            if r.status_code == 200:
                return r.content
            err = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            err = type(e).__name__
        if attempt < ATTEMPTS:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{url}: {err} after {ATTEMPTS} attempts")


def newer_versions(listing: str) -> list[str]:
    """The version folders of the listing that are newer than VERSION."""
    def key(v: str) -> tuple[int, ...]:
        return tuple(int(x) for x in v[1:].split("."))
    found = set(re.findall(r'href="(v\d+(?:\.\d+)*)/"', listing))
    return sorted((v for v in found if key(v) > key(VERSION)), key=key)


def download(start, end):
    newer = newer_versions(_get(ROOT).decode("utf-8", "replace"))
    if newer:
        raise RuntimeError(f"GWL-REA {', '.join(newer)} is published next to {VERSION}: a new version is a new method; "
                           "read its description, then update VERSION in fetch.py")
    yield {"name": NAME, "url": URL, "body": _get(URL)}


def parse_text(text: str) -> pd.DataFrame:
    rows, bad = [], []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = LINE.match(line.strip())
        if not m:
            bad.append(line[:60])
            continue
        num, code = int(m.group(2)), m.group(3)
        if not 1 <= num <= len(CLASSES) or CLASSES[num - 1] != code:
            raise ValueError(f"GWL-REA {m.group(1)}: class {num} {code!r} is not in the list of 30 classes")
        rows.append((dt.date.fromisoformat(m.group(1)), code))
    if bad:
        raise ValueError(f"GWL-REA: {len(bad)} lines not in the form date;number;abbreviation, first {bad[0]!r}")
    if not rows:
        raise ValueError("GWL-REA: no line in the catalogue")
    df = pd.DataFrame(rows, columns=["delivery_date", "gwl"])
    if df["delivery_date"].duplicated().any():
        raise ValueError(f"GWL-REA: a date appears twice, first {df.loc[df['delivery_date'].duplicated(), 'delivery_date'].iloc[0]}")
    return df


def parse(answers: list[dict]) -> pd.DataFrame:
    if not answers:
        return pd.DataFrame({"delivery_date": pd.Series(dtype="object"), "gwl": pd.Series(dtype="object")})
    return parse_text(answers[-1]["body"].decode("utf-8", "replace"))
