# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch DWD's objective weather-type classification (Objektive Wetterlagenklassifikation, WLK):
the class of the 12 UTC analysis of each day and the classes forecast by the same run for
h+12 to h+168.

Draft by Claude, 2026-11-16 (WP5.9). Facts measured before by the swissgrid project
(`swissgrid_project/data/weather_types/README.md`, file of 2026-11-01), and on 2026-11-16:

- One text file with the whole history, `online_wlkvorhersage.txt` (2.3 MB on 2026-11-16), one
  line per run day from 1979-07-01: `YYYYMMDD`, then 11 pairs (2-digit number, 5-letter code):
  the 12 UTC analysis, then the forecasts for h+12, 24, 36, 48, 60, 72, 96, 120, 144, 168. A
  missing pair is printed `-- -----`. The file starts with a literal `<pre>\\n` line and ends
  with a German note on the format (it says "12-Uhr UTC Analysetermin" and lists the leads).
- The forecasts are those of the 12 UTC run: the h+24 class of day D equals the analysis of
  D+1 on 0.799 of 6,145 days (swissgrid project); here, the h+24, h+48 and h+72 classes of the
  run of 2026-11-10 equal the analyses of 11, 12 and 13 November.
- On 2026-11-16 the file was last modified at 16:53 UTC and its last line was the run of
  2026-11-15: a run day's line appears on the next day (a poller ran from 2026-11-16 to measure
  when; `docs/work-packages/WP5.9-weather-regimes-and-types.md`).
- 17,256 analysis days to 2026-10-31, 34 missing, all before 2010. Forecasts: 3 leads (24, 48,
  72) from 2000-02-29, 10 leads from 2002-03-16, some run days with fewer (2022-05-08 has 1).
- The number follows from the code: 1 + wind (XX 0, NO 1, SO 2, SW 3, NW 4) + 5 if humid (F)
  + 10 if letter 4 is Z + 20 if letter 3 is Z. It held on every row of the file of 2026-11-01;
  `fetch` fails on a row that breaks it.
- Letter 3 is the cyclonality near the ground (950 hPa) and letter 4 the cyclonality aloft
  (500 hPa): Bissolli, Dittmann and Lang, "Wetterlagen und Klimadiagnose", Nationalatlas
  Bundesrepublik Deutschland, vol. 3, 2003, pp. 62-63 ("Zyklonalität in Erdbodennähe (3.
  Zeichen)", "in der Höhe (4. Zeichen)"). The swissgrid project had marked the order as
  unverified.

The file is read whole at each call; the rows whose run (init_time) falls in [start, end) are
returned.
"""
from __future__ import annotations

import datetime as dt
import re
import time

import pandas as pd
import requests

URL = ("https://www.dwd.de/DE/leistungen/wetterlagenklassifikation/online_wlkvorhersage.txt"
       "?view=nasPublication&nn=16102")
UTC = dt.timezone.utc
LEADS = [0, 12, 24, 36, 48, 60, 72, 96, 120, 144, 168]  # 0: the 12 UTC analysis
WIND = ["XX", "NO", "SO", "SW", "NW"]
TIMEOUT_S = 120
ATTEMPTS = 4
COLUMNS = ["init_time", "valid_at", "lead_h", "wlk_num", "wlk", "advection", "cyclonality_950hpa",
           "cyclonality_500hpa", "humidity"]
LINE = re.compile(r"^\s*(\d{8})\s+(.*?)\s*$")


def number_of(code: str) -> int:
    """The class number that the code implies (see the docstring)."""
    return 1 + WIND.index(code[:2]) + 5 * (code[4] == "F") + 10 * (code[3] == "Z") + 20 * (code[2] == "Z")


def parse(text: str) -> pd.DataFrame:
    """Every class of the file: one row per run day and lead (lead 0 = the analysis)."""
    rows = []
    for line in text.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        toks = m.group(2).split()
        if len(toks) != 2 * len(LEADS):
            raise ValueError(f"WLK line {m.group(1)}: {len(toks)} fields, expected {2 * len(LEADS)}")
        d = dt.datetime.strptime(m.group(1), "%Y%m%d").replace(hour=12, tzinfo=UTC)
        for lead, num, code in zip(LEADS, toks[0::2], toks[1::2]):
            if num == "--" and code == "-----":
                continue
            if not (num.isdigit() and re.fullmatch(r"(XX|NO|SO|SW|NW)[AZ][AZ][TF]", code)):
                raise ValueError(f"WLK line {m.group(1)}, lead {lead}: unknown pair {num!r} {code!r}")
            if int(num) != number_of(code):
                raise ValueError(f"WLK line {m.group(1)}, lead {lead}: number {num} does not fit code {code}")
            rows.append((d, d + dt.timedelta(hours=lead), lead, int(num), code, code[:2], code[2], code[3], code[4]))
    if not rows:
        raise ValueError("no WLK line found: the format of the file changed")
    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.duplicated(["init_time", "lead_h"]).any():
        raise ValueError("a run day appears twice in the WLK file")
    return df


def _get() -> str:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            r = requests.get(URL, timeout=TIMEOUT_S, headers={"User-Agent": "adele (dataset fetch)"})
            if r.status_code == 200:
                return r.content.decode("latin-1")
            err = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            err = type(e).__name__
        if attempt < ATTEMPTS:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"WLK file: {err} after {ATTEMPTS} attempts")


def fetch(start: dt.datetime, end: dt.datetime) -> pd.DataFrame:
    df = parse(_get())
    keep = (df["init_time"] >= pd.Timestamp(start)) & (df["init_time"] < pd.Timestamp(end))
    return df[keep].reset_index(drop=True)
