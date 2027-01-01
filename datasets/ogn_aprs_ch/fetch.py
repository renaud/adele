# /// script
# requires-python = ">=3.12"
# dependencies = ["ogn-parser==0.3.15", "pandas>=2.2"]
# ///
"""Read the closed hours of the OGN recorder (recorder.py in this folder, D39) as tables.

Source: the live feed of the Open Glider Network, aprs.glidernet.org:14580, which has no history. The
recorder runs as its own service and writes one set of files per UTC hour in HOURS; what it keeps,
drops and replaces is in its docstring. This file never opens a connection.

Format: https://wiki.glidernet.org/wiki:ogn-flavoured-aprs (read on 2026-12-29). Units on the line, and
here: altitude ft --> m, speed kt --> km/h, climb ft/min --> m/s, turn rate "rot" --> degrees/s ("1rot is
the standard aircraft rotation rate of 1 half-turn per minute", so 3 degrees/s). `mAGL` (height above
ground) is not on that page and the parser doesn't know it: read here.

Measured on 30 minutes of the feed (2026-11-30, 12:46 to 13:16 UTC, a Monday; no address was kept):
- A fix is heard by up to 12 receivers: 42,046 receptions of 26,761 fixes. Even (device, time,
  receiver) is not unique (693 rows repeat). So the key is the line's place in its file.
- From the fix to its arrival: median 2 s, 99 % within 8.5 s, longest 2.7 h. So the window is the
  hour of arrival: with the time of the fix, a late line would change an hour that is stored.
- A flying device gives about 2,000 lines an hour. 21 bytes a row in Parquet.

`suspect`: some ground stations decode noise as aircraft, with random types, altitudes up to 65,300 m and
climbs at the limit of the field (9,999 ft/min). And of a real aircraft heard by 17 stations, a few
messages have a wrong type. The share of the most common type tells the two apart. Measured on 38 hours
(2026-12-29 20:00 to 2026-12-31 10:00 UTC; 2,181 pairs of device and hour; share of rows with an impossible
speed, altitude or climb):
- most common type in 70 % of the rows or more: 0 to 4.5 % of the rows of that type, 16 to 34 % of the others;
- in less than 65 %: 23 % or more, of all types. Between the two: 10 pairs only.
Hence MAIN_SHARE: below it no type is the device's own, and all its rows of the hour are marked
(changing_type); above it only the rows of another type (other_type). The rows are kept. The first rule
(3 types or more in an hour: all rows) came from 7 devices of one evening. On 2026-12-30 it marked 24 % of
the rows, most of them of good aircraft (deploy/ogn-suspect.sh corrected the stored hours).

Sign and unit of climb and turn_rate, checked on the evening of 2026-12-29 against the change of altitude and track between two
positions (at most 6 s apart, 4-5 helicopters): climb, 221 pairs, median ratio 1.02, same sign in 98 %;
turn_rate, 59 pairs, median ratio 0.95, same sign in 83 %. Few pairs for turn_rate: repeat with gliders.

The window [start, end) is on received_hour: `revisions: none` then reads each file once. An hour is
closed when its .json is there. When the window reaches the present and the recorder was not connected
in any of the last ALIVE_HOURS closed hours, the fetch fails: the status shows that the recorder
stopped (adele has no check on gaps yet, D21), and nothing is lost by it, because the hours before
were stored by the fetches before.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
from pathlib import Path

import pandas as pd
from ogn_parser import parse

HOURS = Path("/var/lib/adele-ogn/hours")
UTC = dt.timezone.utc
ALIVE_HOURS = 3
MAX_UNREAD = 0.01  # share of the lines of a file that the parser may refuse

MAIN_SHARE = 0.7  # a device has one aircraft type: in an hour, the most common one has at least this share of its rows
MAX_SPEED, MAX_ALTITUDE, MAX_CLIMB = 1200, 15_000, 50.7  # km/h, m, m/s

FT, KT, FPM, ROT = 0.3048, 1.852, 0.3048 / 60, 3.0
AIRCRAFT = ("reserved_0", "glider", "tow_plane", "helicopter", "parachute", "drop_plane", "hang_glider", "paraglider",
            "piston_aircraft", "jet_aircraft", "unknown", "balloon", "airship", "drone", "reserved_14", "static_obstacle")
ADDRESS = ("unknown", "icao", "flarm", "ogn")
AGL = re.compile(r" (-?\d+)mAGL")

POSITIONS = {"received_hour": "datetime64[us, UTC]", "seq": "int64", "valid_at": "datetime64[us, UTC]",
             "received_at": "datetime64[us, UTC]", "device": "object", "aircraft_type": "object",
             "address_type": "object", "protocol": "object", "latitude": "float64", "longitude": "float64",
             "altitude": "float64", "height_above_ground": "Int64", "climb": "float64", "turn_rate": "float64",
             "ground_speed": "float64", "track": "Int64", "receiver": "object", "signal_quality": "float64",
             "error_count": "Int64", "suspect": "object"}
RECEIVERS = {"received_hour": "datetime64[us, UTC]", "seq": "int64", "valid_at": "datetime64[us, UTC]",
             "received_at": "datetime64[us, UTC]", "receiver": "object", "latitude": "float64", "longitude": "float64",
             "altitude": "float64", "version": "object", "aircraft_now": "Int64", "aircraft_last_hour": "Int64",
             "noise": "float64"}
RECORDING = {"received_hour": "datetime64[us, UTC]", "delivery_start": "datetime64[us, UTC]", "connected_s": "float64",
             "connections": "int64", "lines": "int64", "positions": "int64", "opted_out": "int64", "receivers": "int64"}


def fetch(start: dt.datetime, end: dt.datetime) -> dict[str, pd.DataFrame]:
    closed = closed_hours()
    now = dt.datetime.now(UTC)
    if end >= now:
        _check_alive(closed, now)
    hours = [h for h in closed if start <= h < end]
    return {"positions": _table(POSITIONS, [_positions(h) for h in hours]),
            "receivers": _table(RECEIVERS, [_receivers(h) for h in hours]),
            "recording": _table(RECORDING, [_recording(h) for h in hours])}


def closed_hours() -> list[dt.datetime]:
    if not HOURS.is_dir():
        raise RuntimeError(f"{HOURS} is not there or not readable: is adele-ogn.service installed?")
    return sorted(dt.datetime.strptime(p.stem, "%Y-%m-%dT%H").replace(tzinfo=UTC) for p in HOURS.glob("*.json"))


def _file(hour: dt.datetime, end: str) -> Path:
    return HOURS / f"{hour:%Y-%m-%dT%H}.{end}"


def _stats(hour: dt.datetime) -> dict:
    return json.loads(_file(hour, "json").read_text())


def _check_alive(closed: list[dt.datetime], now: dt.datetime) -> None:
    recent = [h for h in closed if h >= now - dt.timedelta(hours=ALIVE_HOURS + 1)]
    if not any(_stats(h)["connected_s"] > 0 for h in recent):
        last = f"{closed[-1]:%Y-%m-%d %H}:00 UTC" if closed else "none"
        raise RuntimeError(f"the recorder closed no hour with a connection in the last {ALIVE_HOURS} hours (last closed "
                           f"hour: {last}). Look: systemctl status adele-ogn; journalctl -u adele-ogn")


def _table(columns: dict[str, str], parts: list[pd.DataFrame]) -> pd.DataFrame:
    parts = [p for p in parts if len(p)]
    df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=list(columns))
    return df[list(columns)].astype(columns)


def _seconds(stamp: str, received: float) -> int:
    """Epoch seconds of HHMMSSh (or DDHHMMz): the time of day closest to the time of arrival."""
    a, b, c = int(stamp[:2]), int(stamp[2:4]), int(stamp[4:6])
    of_day = a * 3600 + b * 60 + c if stamp[6] == "h" else b * 3600 + c * 60
    t = int(received // 86400) * 86400 + of_day
    if t > received + 43200:
        return t - 86400
    return t + 86400 if t < received - 43200 else t


def _lines(hour: dt.datetime, kind: str):
    """(seq, time of arrival, line, the parsed packet) for each line of a file."""
    n = bad = 0
    with gzip.open(_file(hour, f"{kind}.gz"), "rt", encoding="utf-8") as fh:
        for seq, text in enumerate(fh):
            n += 1
            received, _, line = text.rstrip("\n").partition(" ")
            packet = parse(line)[0].get("aprs_packet")
            if packet is None:
                bad += 1
                continue
            yield seq, float(received), line, packet
    if bad:
        print(f"{hour:%Y-%m-%dT%H} {kind}: {bad} of {n} lines not read by the parser")
        if bad > MAX_UNREAD * n:
            raise RuntimeError(f"{hour:%Y-%m-%dT%H} {kind}: the parser refused {bad} of {n} lines")


def _frame(hour: dt.datetime, columns: dict[str, str], rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=[c for c in columns if c not in ("received_hour", "suspect")])
    df["received_hour"] = pd.Timestamp(hour)
    df["valid_at"] = pd.to_datetime(df["valid_at"], unit="s", utc=True)
    df["received_at"] = pd.to_datetime((df["received_at"].astype("float64") * 1000).round().astype("int64"), unit="ms", utc=True)
    if "suspect" in columns:
        df["suspect"] = _suspect(df)
    return df[list(columns)].astype(columns)


def _suspect(df: pd.DataFrame) -> pd.Series:
    """The marks of one hour."""
    out = pd.Series([None] * len(df), index=df.index, dtype="object")
    number = df[["ground_speed", "altitude", "climb"]].astype("float64")
    out[(number["ground_speed"] > MAX_SPEED) | (number["altitude"] > MAX_ALTITUDE)
        | (number["climb"].abs() >= MAX_CLIMB)] = "impossible_value"
    count = df.groupby(["device", "aircraft_type"])["device"].transform("size")
    most, rows = count.groupby(df["device"]).transform("max"), df.groupby("device")["device"].transform("size")
    out[count < most] = "other_type"
    out[most / rows < MAIN_SHARE] = "changing_type"
    return out


def _scaled(v, factor: float, digits: int):
    return None if v is None else round(float(v) * factor, digits)


def _positions(hour: dt.datetime) -> pd.DataFrame:
    rows = []
    for seq, received, line, a in _lines(hour, "positions"):
        p = a["position"]
        agl = AGL.search(line)
        rows.append((seq, _seconds(p["timestamp"], received), received, f"{p['address']:06X}", AIRCRAFT[p["aircraft_type"]],
                     ADDRESS[p["address_type"]], "fanet" if a["to"] == "OGNFNT" else "flarm",
                     round(p["latitude"], 6), round(p["longitude"], 6), _scaled(p.get("altitude"), FT, 1),
                     int(agl[1]) if agl else None, _scaled(p.get("climb_rate"), FPM, 2), _scaled(p.get("turn_rate"), ROT, 1),
                     _scaled(p.get("speed"), KT, 1), p.get("course"), a["via"][-1],
                     _scaled(p.get("signal_quality"), 1, 1), p.get("error")))
    return _frame(hour, POSITIONS, rows)


def _receivers(hour: dt.datetime) -> pd.DataFrame:
    rows = []
    for seq, received, _, a in _lines(hour, "receivers"):
        p, s = a.get("position") or {}, a.get("status") or {}
        stamp = p.get("timestamp") or s.get("timestamp")
        rows.append((seq, _seconds(stamp, received), received, a["from"], _scaled(p.get("latitude"), 1, 6),
                     _scaled(p.get("longitude"), 1, 6), _scaled(p.get("altitude"), FT, 1), s.get("version"),
                     s.get("visible_senders"), s.get("senders"), _scaled(s.get("noise"), 1, 2)))
    return _frame(hour, RECEIVERS, rows)


def _recording(hour: dt.datetime) -> pd.DataFrame:
    s = _stats(hour)
    out = sum(s["dropped"].get(k, 0) for k in ("no_tracking", "stealth", "ddb_not_tracked"))
    t = pd.Timestamp(hour)
    return pd.DataFrame([(t, t, round(s["connected_s"], 1), s["connections"], s["lines"], s["positions"], out,
                          s["receivers"])], columns=list(RECORDING))
