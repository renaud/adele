# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2", "pandas>=2.2", "requests>=2.31"]
# ///
"""Solar eclipses seen from Bern and Zurich, 2001-2040: the local circumstances (contacts,
magnitude, obscuration, height of the sun) computed from NASA's Besselian elements.

One table without a time column (D22), `local_circumstances`, returned whole at every call: one
row per eclipse and place where the moon's penumbra reaches the place.

Source: Fred Espenak's eclipse pages at NASA GSFC. The decade catalogues
https://eclipse.gsfc.nasa.gov/SEdecade/SEdecade<YYYY>.html list every solar eclipse with a code
such as SE2026Aug12T (T total, A annular, P partial, H hybrid); the page
https://eclipse.gsfc.nasa.gov/SEbeselm/SEbeselm2001/<code>beselm.html gives its Besselian
elements: x, y, d, l1, l2, mu as polynomials in t = t1 - t0 (hours of dynamical time), tan f1,
tan f2, t0 and Delta T. Pages read 2026-11-16 (WP5.8): SE2026Aug12Tbeselm.html (13 KB, last
modified 2017-08-25), SEdecade2021.html (33 KB).

Method (from the swissgrid project, code/datasets/build_calendar.py, 2026-10-31): local
circumstances from the Besselian elements as in Meeus, Astronomical Algorithms, ch. 54, with the
hour angle H = mu + longitude - 0.00417807 Delta T. Search step 0.5 s over t0 +- 3 h, the span
in which NASA's elements are valid. First and last contact: the first and last instants at which
the penumbra reaches the place (m < L1); maximum: the smallest distance between the shadow's
axis and the place, as in NASA's tables. Magnitude: the fraction of the sun's diameter covered;
obscuration: the fraction of its disc covered (the area of two overlapping discs). Height of the
sun: geocentric, without refraction. The swissgrid project's values of 2015-03-20 at Bern equal
Espenak's table of local circumstances to the minute and to the third decimal (magnitude 0.751,
obscuration 0.696; 08:24, 09:32, 10:44 UT); checks.yaml holds that and five other published
values.

The places: Bern (46.948 N, 7.447 E, 540 m) and Zurich (47.377 N, 8.542 E, 408 m), approximate
coordinates of the city centres. The accuracy of the times is about one minute (the coordinates,
Delta T, the 0.5 s step and the polynomials).
"""
from __future__ import annotations

import datetime as dt
import html
import re
import sys
import time

import numpy as np
import pandas as pd
import requests

DECADES = (2001, 2011, 2021, 2031)
YEARS = (2001, 2040)
CATALOGUE = "https://eclipse.gsfc.nasa.gov/SEdecade/SEdecade{}.html"
ELEMENTS = "https://eclipse.gsfc.nasa.gov/SEbeselm/SEbeselm2001/{}beselm.html"
PLACES = {"Bern": (46.948, 7.447, 540.0), "Zurich": (47.377, 8.542, 408.0)}  # lat N, lon E, height m
KINDS = {"T": "total", "A": "annular", "P": "partial", "H": "hybrid"}
VALID_H = 3.0  # NASA fitted the polynomials over t0 +- 3 h ("valid over the period")
SEARCH_H = 3.5  # Bern's first contact of 2005-10-03 lies 12 min before that span
CODE_RE = re.compile(r"SEplot/SEplot\d{4}/(SE(\d{4})([A-Z][a-z]{2})(\d{2})([TAPH]))\.GIF")
UTC = dt.timezone.utc
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "adele-fetch/1 (open data)"


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _get(url: str) -> str:
    for attempt in range(4):
        try:
            r = SESSION.get(url, timeout=(30, 120))
            if r.status_code < 500:
                r.raise_for_status()
                return r.text
        except requests.RequestException:
            if attempt == 3:
                raise
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()
    return ""


def eclipses(page: str) -> list[tuple[str, dt.date, str]]:
    """(code, date, kind) of every eclipse of a decade catalogue."""
    out = []
    for code, y, mon, d, k in CODE_RE.findall(page):
        day = dt.datetime.strptime(f"{y} {mon} {d}", "%Y %b %d").date()
        out.append((code, day, KINDS[k]))
    return sorted(set(out), key=lambda e: e[1])


def elements(page: str, code: str) -> dict:
    """The Besselian elements of one page: polynomial coefficients, tan f1, tan f2, t0 (h TDT), Delta T (s)."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    i = text.find("Polynomial Besselian Elements")
    if i < 0:
        raise RuntimeError(f"{code}: no table of polynomial Besselian elements")
    rows = {}
    for line in text[i:].splitlines():
        parts = line.split()
        if parts and parts[0] in "0123" and len(parts) >= 3 and parts[0] not in rows:
            try:
                rows[parts[0]] = [float(v) for v in parts[1:]]
            except ValueError:
                continue
        if len(rows) == 4:
            break
    if [len(rows.get(n, [])) for n in "0123"] != [6, 6, 5, 2]:
        raise RuntimeError(f"{code}: unexpected shape of the polynomial table {[(n, len(v)) for n, v in rows.items()]}")
    r0, r1, r2, r3 = (rows[n] for n in "0123")
    tf = re.findall(r"Tan\s*\S?\s*([12])\s*=\s*([0-9.]+)", text)
    t0 = re.search(r"(\d{1,2}):(\d{2}):(\d{2}(?:\.\d)?)\s*TDT\s*\(=t0\)", text)
    dT = re.search(r"ΔT\s*=\s*(-?[0-9.]+)\s*s", text)
    if len(dict(tf)) != 2 or not t0 or not dT:
        raise RuntimeError(f"{code}: tan f1/f2, t0 or Delta T not found")
    tf = dict(tf)
    return {
        "x": [r0[0], r1[0], r2[0], r3[0]], "y": [r0[1], r1[1], r2[1], r3[1]],
        "d": [r0[2], r1[2], r2[2]], "l1": [r0[3], r1[3], r2[3]], "l2": [r0[4], r1[4], r2[4]],
        "mu": [r0[5], r1[5]], "tf1": float(tf["1"]), "tf2": float(tf["2"]),
        "t0": int(t0.group(1)) + int(t0.group(2)) / 60 + float(t0.group(3)) / 3600, "dT": float(dT.group(1)),
    }


def _poly(c, t):
    return sum(ci * t ** i for i, ci in enumerate(c))


def _observer(lat: float, h: float) -> tuple[float, float]:
    """rho sin(phi'), rho cos(phi') of the place (Meeus ch. 11, flattening 1/298.257)."""
    u = np.arctan(0.99664719 * np.tan(np.radians(lat)))
    return (0.99664719 * np.sin(u) + h / 6378140.0 * np.sin(np.radians(lat)),
            np.cos(u) + h / 6378140.0 * np.cos(np.radians(lat)))


def _overlap_fraction(rs: float, rm: float, m: float) -> float:
    """Fraction of the sun's disc (radius rs) covered by the moon's disc (radius rm), centres m apart."""
    if m >= rs + rm:
        return 0.0
    if m <= abs(rs - rm):
        return min(1.0, rm * rm / (rs * rs))
    a1 = np.arccos((m * m + rs * rs - rm * rm) / (2 * m * rs))
    a2 = np.arccos((m * m + rm * rm - rs * rs) / (2 * m * rm))
    area = rs * rs * a1 + rm * rm * a2 - 0.5 * np.sqrt((-m + rs + rm) * (m + rs - rm) * (m - rs + rm) * (m + rs + rm))
    return float(area / (np.pi * rs * rs))


def local_circumstances(e: dict, lat: float, lon: float, h: float) -> dict | None:
    """Contacts, maximum, magnitude, obscuration and heights of the sun; None when the penumbra misses."""
    rs_, rc_ = _observer(lat, h)
    t = np.arange(-SEARCH_H, SEARCH_H, 0.5 / 3600)
    x, y = _poly(e["x"], t), _poly(e["y"], t)
    d = np.radians(_poly(e["d"], t))
    hh = np.radians(_poly(e["mu"], t) + lon - 0.00417807 * e["dT"])
    xi = rc_ * np.sin(hh)
    eta = rs_ * np.cos(d) - rc_ * np.cos(hh) * np.sin(d)
    zeta = rs_ * np.sin(d) + rc_ * np.cos(hh) * np.cos(d)
    m = np.hypot(x - xi, y - eta)
    l1 = _poly(e["l1"], t) - zeta * e["tf1"]
    l2 = _poly(e["l2"], t) - zeta * e["tf2"]
    inside = m < l1  # the penumbra covers the place's projection on the fundamental plane
    seen = inside & (zeta > 0)  # ... while the sun is above the place's horizon (geometric)
    if not seen.any():
        return None  # also an eclipse whose shadow crosses the place's meridian on the night side
    j = int(np.argmax(seen))
    i0 = j
    while i0 > 0 and inside[i0 - 1]:
        i0 -= 1
    i1 = j
    while i1 < len(t) - 1 and inside[i1 + 1]:
        i1 += 1
    if i0 == 0 or i1 == len(t) - 1:
        raise RuntimeError(f"the eclipse at the place runs past t0 +- {SEARCH_H} h")
    k = i0 + int(np.argmin(m[i0:i1 + 1]))
    rs, rm = (l1[k] + l2[k]) / 2, (l1[k] - l2[k]) / 2
    outside = max(0.0, -VALID_H - t[i0], t[i1] - VALID_H) * 60  # minutes beyond the span of NASA's fit
    return {"outside_min": outside, "first": e["t0"] + t[i0] - e["dT"] / 3600, "max": e["t0"] + t[k] - e["dT"] / 3600,
            "last": e["t0"] + t[i1] - e["dT"] / 3600,
            "magnitude": float((l1[k] - m[k]) / (l1[k] + l2[k])), "obscuration": _overlap_fraction(rs, rm, m[k]),
            "alt_first": float(np.degrees(np.arcsin(zeta[i0]))), "alt_max": float(np.degrees(np.arcsin(zeta[k]))),
            "alt_last": float(np.degrees(np.arcsin(zeta[i1])))}


def _instant(hours_ut: float, day: dt.date) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime.combine(day, dt.time(), UTC) + dt.timedelta(seconds=round(hours_ut * 3600)))


def fetch(start: dt.datetime, end: dt.datetime) -> dict[str, pd.DataFrame]:
    """The whole table, whatever the window (a table without a time column)."""
    found = []
    for dec in DECADES:
        found += [e for e in eclipses(_get(CATALOGUE.format(dec))) if YEARS[0] <= e[1].year <= YEARS[1]]
    years = sorted({d.year for _, d, _ in found})
    if not found or years[0] > YEARS[0] or years[-1] < YEARS[1]:
        raise RuntimeError(f"the catalogues gave eclipses for the years {years[:1]}..{years[-1:]}, expected {YEARS}")
    say(f"{len(found)} eclipses in {YEARS[0]}-{YEARS[1]}")
    rows = []
    for code, day, kind in found:
        url = ELEMENTS.format(code)
        e = elements(_get(url), code)
        for place, (lat, lon, h) in PLACES.items():
            try:
                r = local_circumstances(e, lat, lon, h)
            except RuntimeError as err:
                raise RuntimeError(f"{code} at {place}: {err}") from None
            if r is None:
                continue
            note = []
            if r["alt_max"] < 0:
                note.append("the sun is below the horizon at the maximum")
            elif r["alt_last"] < 0:
                note.append("the sun sets before the last contact")
            if r["alt_first"] < 0:
                note.append("the sun rises after the first contact")
            if r["outside_min"] > 0:
                note.append(f"a contact lies {r['outside_min']:.0f} min outside the 6 hours for which NASA fitted "
                            "the elements; the polynomials are extended")
            rows.append({"eclipse_date": day, "place": place, "kind": kind, "lat": lat, "lon": lon, "height": h,
                         "first_contact": _instant(r["first"], day), "maximum": _instant(r["max"], day),
                         "last_contact": _instant(r["last"], day), "magnitude": round(r["magnitude"], 3),
                         "obscuration": round(r["obscuration"], 3), "sun_altitude_first": round(r["alt_first"], 1),
                         "sun_altitude_max": round(r["alt_max"], 1), "sun_altitude_last": round(r["alt_last"], 1),
                         "note": "; ".join(note) or None, "elements_url": url})
    if not rows:
        raise RuntimeError("no eclipse reaches Bern or Zurich: the parse or the computation is wrong")
    df = pd.DataFrame(rows).sort_values(["eclipse_date", "place"], ignore_index=True)
    say(f"local_circumstances: {len(df)} rows, {df.eclipse_date.nunique()} eclipses")
    return {"local_circumstances": df}


if __name__ == "__main__":
    now = dt.datetime.now(UTC)
    print(fetch(now, now)["local_circumstances"].to_string())
