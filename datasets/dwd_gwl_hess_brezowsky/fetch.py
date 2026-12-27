# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31", "pypdf>=6.0"]
# ///
"""Fetch the Grosswetterlagen after Hess and Brezowsky that DWD's forecast centre assigns to each
day, from DWD's monthly PDFs (from 2010-01).

Draft by Claude, 2026-11-16 (WP5.9). Facts measured before by the swissgrid project
(`swissgrid_project/data/weather_types/README.md`, PDFs of 2026-10-31 and 2026-11-01) and on
2026-11-16:

- One page per year, https://www.dwd.de/DE/leistungen/grosswetterlage/<YYYY>/grosswetterlage.html,
  links one PDF per month (`gwl_<month in German>.pdf?__blob=publicationFile&v=<n>`), from 2010.
  2010-2015 also have a PDF for the whole year (`gwl_zusammenfassung.pdf`), not read: the monthly
  PDFs print the same days (0 dates with different types, swissgrid project).
- A monthly PDF ("erstellt durch die Vorhersage- und Beratungszentrale, Offenbach", "Ausgabe:
  DD.MM.YYYY") holds the count tables of the year so far and the list of the days of its month,
  one line per day: weekday, date, code ("Dienstag, den 01. September   Wz"), then a short text.
  pypdf's layout mode gives the code on the line of its day in every PDF of 2010-01 to 2026-09
  (checked against the swissgrid project's table made with pdftotext: see the WP5.9 doc).
  the server has no pdftotext (2026-11-16), hence pypdf, declared above.
- The code is printed in varying case (TRW, WZ, HNFZ) and Ü for U: stored in DWD's spelling of
  the legend (TrW, Wz, HNFz, U).
- A PDF appears a median of 33 days after its month (2016-2026); September 2026 came on
  2026-11-02. DWD re-issues PDFs in place, sometimes years later and in batches: on 2025-05-03
  every month from 2022-01 on, in 2015-12 to 2016-03 every month of 2010-2015. The old version is
  not kept by DWD, so the answers are kept by adele (adele.raw: keep, D33) and the lookback covers
  every year listed.
- The PDFs of 2021 on are about 0.9 MB, the older ones about 0.2 MB.
- The legend of each PDF gives the Grosswettertyp (W, SW, NW, HM, TM, N, E, S), the circulation
  form (zonal, gemischt, meridional) and how a type is counted ("GW zählt als": a, z, H+a,
  T+z); they are fixed per type and declared below.

`download` reads the year pages of the window and yields the PDF of each month that overlaps
it; `parse` returns the days of every PDF. `download` fails when a month that ended more than
92 days ago has no PDF: the page changed, or DWD is late.
"""
from __future__ import annotations

import calendar
import datetime as dt
import io
import logging
import re
import time

import pandas as pd
import requests

DWD = "https://www.dwd.de"
YEAR_PAGE = DWD + "/DE/leistungen/grosswetterlage/{y}/grosswetterlage.html"
FIRST_YEAR = 2010  # the first year page
MONTHS = ["januar", "februar", "maerz", "april", "mai", "juni", "juli", "august", "september", "oktober",
          "november", "dezember"]
MONTH_OF = {m: i + 1 for i, m in enumerate(MONTHS)} | {"märz": 3}
WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
LATE_DAYS = 92  # a month that ended longer ago than this must have its PDF
TIMEOUT_S = 120
ATTEMPTS = 4
PAUSE_S = 0.5  # between two downloads
# code, Grosswettertyp, circulation form, cyclonality (a/z; H+a counts as a, T+z as z), from the
# legend and the count tables of the PDFs (e.g. gwl_september.pdf of 2026)
GWL = [
    ("Wa", "W", "zonal", "a"), ("Wz", "W", "zonal", "z"), ("Ws", "W", "zonal", "z"), ("Ww", "W", "zonal", "z"),
    ("SWa", "SW", "mixed", "a"), ("SWz", "SW", "mixed", "z"), ("NWa", "NW", "mixed", "a"),
    ("NWz", "NW", "mixed", "z"), ("HM", "HM", "mixed", "a"), ("BM", "HM", "mixed", "a"), ("TM", "TM", "mixed", "z"),
    ("Na", "N", "meridional", "a"), ("Nz", "N", "meridional", "z"), ("HNa", "N", "meridional", "a"),
    ("HNz", "N", "meridional", "z"), ("HB", "N", "meridional", "a"), ("TrM", "N", "meridional", "z"),
    ("NEa", "E", "meridional", "a"), ("NEz", "E", "meridional", "z"), ("HFa", "E", "meridional", "a"),
    ("HFz", "E", "meridional", "z"), ("HNFa", "E", "meridional", "a"), ("HNFz", "E", "meridional", "z"),
    ("SEa", "E", "meridional", "a"), ("SEz", "E", "meridional", "z"), ("Sa", "S", "meridional", "a"),
    ("Sz", "S", "meridional", "z"), ("TB", "S", "meridional", "z"), ("TrW", "S", "meridional", "z"),
    ("U", "U", "transition", None),
]
BY_UPPER = {g[0].upper(): g for g in GWL} | {"Ü": GWL[-1]}
COLUMNS = ["delivery_date", "gwl", "grosswettertyp", "circulation", "cyclonality", "issued"]
DAY = re.compile(r"^\s*(" + "|".join(w.capitalize() for w in WEEKDAYS) + r"),?\s+(?:den\s+)?(\d{1,2})\.\s*"
                 r"([A-Za-zÄÖÜäöü]+)(?:\s+(?:19|20)\d\d)?\s*(\S*)")
ISSUED = re.compile(r"Ausgabe:\s*(\d{1,2})\.(\d{1,2})\.(\d{4})")


def _get(session: requests.Session, url: str) -> requests.Response | None:
    """The answer, or None for HTTP 404 (a year page that does not exist yet)."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            r = session.get(url, timeout=TIMEOUT_S)
            if r.status_code == 200:
                return r
            if r.status_code == 404:
                return None
            err = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            err = type(e).__name__
        if attempt < ATTEMPTS:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{url.split('?')[0]}: {err} after {ATTEMPTS} attempts")


def months_of(start: dt.datetime, end: dt.datetime) -> list[tuple[int, int]]:
    """The calendar months that overlap [start, end), from 2010 on (a month taken as its dates)."""
    first = max(start.date(), dt.date(FIRST_YEAR, 1, 1))
    last = (end - dt.timedelta(microseconds=1)).date()
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def links(html: str, year: int) -> dict[int, str]:
    """month --> URL of its PDF, from a year page."""
    out = {}
    for part in re.findall(r'href="/DE/leistungen/grosswetterlage/%d/gwl_([a-z]+)\.pdf[^"]*"' % year, html):
        if part in MONTH_OF:  # the link may hold ";jsessionid=..." before its query: the URL is built anew
            out[MONTH_OF[part]] = f"{DWD}/DE/leistungen/grosswetterlage/{year}/gwl_{part}.pdf?__blob=publicationFile"
    return out


def download(start, end, today: dt.date | None = None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    s = requests.Session()
    s.headers["User-Agent"] = "adele (dataset fetch)"
    wanted = months_of(start, end)
    pages = {}
    for y in sorted({y for y, _ in wanted}):
        r = _get(s, YEAR_PAGE.format(y=y))
        pages[y] = links(r.text, y) if r is not None else {}
    missing = []
    for y, m in wanted:
        url = pages[y].get(m)
        if url is None:
            month_end = dt.date(y, m, calendar.monthrange(y, m)[1])
            if (today - month_end).days > LATE_DAYS:
                missing.append(f"{y}-{m:02d}")
            continue
        r = _get(s, url)
        if r is None or r.content[:4] != b"%PDF":
            raise RuntimeError(f"{url.split('?')[0]}: not a PDF")
        yield {"name": f"gwl_{y}_{m:02d}.pdf", "url": url, "body": r.content}
        time.sleep(PAUSE_S)
    if missing:
        raise RuntimeError(f"no PDF on DWD's year pages for {', '.join(missing)}, more than {LATE_DAYS} days after "
                           "the month: the page changed, or DWD is late")


def pdf_text(body: bytes) -> tuple[str, str]:
    """The text of the PDF in pypdf's layout mode (the day lines keep their columns) and in its
    plain mode (layout mode drops rotated text, where the PDFs of 2016-2020 print 'Ausgabe')."""
    from pypdf import PdfReader  # declared in the script block; not needed to import this module

    logging.getLogger("pypdf").setLevel(logging.ERROR)  # "Rotated text discovered" on every page of 2016-2020
    pages = PdfReader(io.BytesIO(body)).pages
    return ("\n".join(p.extract_text(extraction_mode="layout") for p in pages),
            "\n".join(p.extract_text() for p in pages))


def _code_alone(line: str) -> str | None:
    """The code on a line that holds a code in the column of the codes and no day (layout mode
    sometimes puts a day's code one line above or below it)."""
    m = re.match(r"^\s{10,}(\S+)(?:\s|$)", line)
    return m.group(1) if m and m.group(1).upper() in BY_UPPER and not DAY.match(line) else None


def parse_month(text: str, plain: str, year: int, month: int) -> pd.DataFrame:
    """The days of one monthly PDF, checked: every day of the month once, weekdays, known codes."""
    iss = ISSUED.search(text) or ISSUED.search(plain)
    if not iss:
        raise ValueError(f"GWL {year}-{month:02d}: no 'Ausgabe' date in the PDF")
    issued = dt.date(int(iss.group(3)), int(iss.group(2)), int(iss.group(1)))
    try:
        return _days(text, year, month, issued)
    except ValueError as e:  # the day list of the PDFs of 2016-2020 is rotated: layout mode drops it
        try:
            return _days(plain, year, month, issued)
        except ValueError:
            raise e from None


def _days(text: str, year: int, month: int, issued: dt.date) -> pd.DataFrame:
    lines = text.splitlines()
    days = []  # (line index, date, weekday, code or None)
    for k, line in enumerate(lines):
        d = DAY.match(line)
        if d and MONTH_OF.get(d.group(3).lower()) == month:  # not a date of another month in the short texts
            code = d.group(4) if d.group(4).upper() in BY_UPPER else None
            days.append((k, dt.date(year, month, int(d.group(2))), d.group(1).lower(), code))
    alone = {k: c for k, line in enumerate(lines) if (c := _code_alone(line))}
    used, rows = set(), []
    for k, day, wd, code in days:
        if code is None:
            j = next((j for j in (k - 1, k + 1, k - 2, k + 2) if j in alone and j not in used), None)
            if j is None:
                raise ValueError(f"GWL {year}-{month:02d}: no code for {day} near its line")
            used.add(j)
            code = alone[j]
        if day.weekday() != WEEKDAYS.index(wd):
            raise ValueError(f"GWL {year}-{month:02d}: {day} printed as {wd}")
        g = BY_UPPER[code.upper()]
        rows.append((day, g[0], g[1], g[2], g[3], issued))
    df = pd.DataFrame(rows, columns=COLUMNS)
    expected = {dt.date(year, month, i) for i in range(1, calendar.monthrange(year, month)[1] + 1)}
    if df["delivery_date"].duplicated().any() or set(df["delivery_date"]) != expected:
        raise ValueError(f"GWL {year}-{month:02d}: {len(df)} day lines for {len(expected)} days, "
                         f"missing {sorted(expected - set(df['delivery_date']))[:5]}")
    return df


def parse(answers: list[dict]) -> pd.DataFrame:
    frames = []
    for a in answers:
        m = re.fullmatch(r"gwl_(\d{4})_(\d{2})\.pdf", a["name"])
        if not m:
            raise ValueError(f"unexpected answer {a['name']!r}")
        frames.append(parse_month(*pdf_text(a["body"]), int(m.group(1)), int(m.group(2))))
    if not frames:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS})
    df = pd.concat(frames, ignore_index=True)
    # the same month twice in one call (a backfill window): the version issued last
    return df.sort_values(["delivery_date", "issued"]).drop_duplicates("delivery_date", keep="last").reset_index(drop=True)
