#!/usr/bin/env python3
"""Records the live feed of the Open Glider Network (OGN) over Switzerland and 50 km around it.

OGN keeps no public history: a position that nobody records is lost. adele does not stream (SPEC.md,
Non-goals), so this program runs beside it, as its own service (deploy/adele-ogn.service, D39). It
writes one set of files per UTC hour; fetch.py reads the closed hours, like any other source.

    recorder.py --dir /var/lib/adele-ogn --run-dir /run/adele-ogn

Standard library only. Files, in --dir:

    open/<hour>.positions.gz, .receivers.gz, .json    the current hour
    hours/<hour>.positions.gz, .receivers.gz, .json   closed hours, never changed afterwards
    ddb.json                                          the devices that must not be tracked

<hour> is the UTC hour in which the lines arrived (2026-12-30T14). A line is the time of arrival
(epoch seconds, ms), a space, and the APRS line. The .json (seconds connected, lines kept, lines
dropped by reason) is moved to hours/ last: an hour is closed when its .json is there.

What is kept (measured on 2026-11-30, 30 minutes, 4,400 lines a minute):
- positions: FLARM (OGFLR, OGFLR6, OGFLR7) and FANET (OGNFNT) received by radio. Not ADS-B (57 % of
  the feed), ADS-L, the phone apps, weather stations, status lines.
- receivers: position and status lines of the ground stations. They tell "no aircraft" from "no
  receiver".

Privacy, applied before anything is written:
- dropped: beacons with the no-tracking or the stealth flag; devices that OGN's device database (DDB,
  read once a day) marks as not tracked, also when only the callsign or the `r` field (the original
  address) names them; lines without an address. Without a DDB younger than 7 days, nothing is
  recorded.
- the address is replaced by 6 hex digits of an HMAC. Its key is random, changes every UTC day and is
  only in --run-dir (/run, in memory): it survives a restart of the service, not a reboot.
- a line is built again from the fields listed here; anything else in it is left out. A last test
  drops a line that still holds an original address.

A connection that is silent for 60 s is closed and opened again. Below --min-free-gb of free disk the
recorder disconnects and waits: the disk belongs to other services too.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sys
import threading
import time
import urllib.request
import zlib
from pathlib import Path

VERSION = "0.1"
HOST, PORT = "aprs.glidernet.org", 14580
# a/latN/lonW/latS/lonE: the box around Switzerland and 50 km (99.4 % of its lines lie within the 50 km)
AREA = "a/48.26/5.30/45.37/11.13"
LOGIN_NAME = "ADLOGN1"
DDB_URL = "https://ddb.glidernet.org/download/?j=1"

KEEPALIVE_S = 240  # the server closes a client that is silent for 30 min
SILENT_S = 60  # the server sends a comment about every 20 s
FLUSH_S = 30  # what a crash can lose
BACKOFF_S = (1, 2, 5, 10, 30, 60)
DDB_EVERY_S, DDB_RETRY_S, DDB_MAX_AGE_S = 86_400, 600, 7 * 86_400
DDB_MIN_DEVICES = 10_000  # 30,000 devices in 2025: a much shorter answer is not the database
KINDS = ("positions", "receivers")


def log(text: str) -> None:
    print(text, flush=True)  # journald adds the time. Never a line of the feed, never an address


# --- one line --------------------------------------------------------------------------------------
HEAD = re.compile(r"([A-Za-z0-9_-]{1,9})>([A-Z0-9]{1,9}),([A-Za-z0-9_*,-]+):(.*)")
AIRCRAFT_DST = re.compile(r"OGFLR\d?|OGNFNT")
DEVICE_NAME = re.compile(r"(FLR|ICA|OGN|FNT|RND)([0-9A-F]{6})")
POSITION = re.compile(r"/(\d{6}[hz]\d{4}\.\d\d[NS].\d{5}\.\d\d[EW](.)(?:\d{3}/\d{3})?(?:/A=(?:\d{6}|-\d{5}))?)(?: (.*))?")
WEATHER = re.compile(r"/\d{6}[hz]\d{4}\.\d\d[NS].\d{5}\.\d\d[EW]_.*")
STATUS = re.compile(r">(\d{6}[hz]) (.*)")
ID = re.compile(r"id([0-9A-F]{2})([0-9A-F]{6})")
ORIGINAL = re.compile(r"r([0-9A-F]{6})")
# position enhancement, climb, turn rate, flight level, signal, errors, frequency, GPS, versions, power, height
AIRCRAFT_TOKEN = re.compile(r"![0-9A-Za-z]{3}!|[+-]\d+fpm|[+-]\d+\.\d+rot|FL\d+\.\d+|-?\d+\.\d+dB|\d+e|[+-]\d+\.\d+kHz"
                            r"|gps\d+x\d+|s\d+\.\d+|h[0-9A-F]{2}|[+-]\d+\.\d+dBm|-?\d+mAGL")
RECEIVER_TOKEN = re.compile(r"v\d[\w.-]*|CPU:\d+\.\d+|\d+/\d+Acfts\[1h\]|RF:[\w+./@\[\]-]+")
STEALTH, NO_TRACKING = 0x80, 0x40


def clean(line: str, untracked: frozenset[str], pseudonym) -> tuple[str | None, str]:
    """(kind, the line to write) or (None, the reason for dropping it). `pseudonym(address)` --> 6 hex digits."""
    m = HEAD.fullmatch(line)
    if m is None:
        return None, "malformed"
    src, dst, path, body = m.groups()
    via = path.split(",")
    if AIRCRAFT_DST.fullmatch(dst):
        return _clean_aircraft(src, dst, via, body, untracked, pseudonym)
    if dst in ("OGNSDR", "APRS") and via[0] == "TCPIP*":
        return _clean_receiver(src, dst, via, body)
    return None, "other_source"


def _clean_aircraft(src, dst, via, body, untracked, pseudonym):
    if "TCPIP*" in via:
        return None, "not_by_radio"
    if body.startswith(">"):
        return None, "status_line"
    if WEATHER.fullmatch(body):
        return None, "weather_station"
    m = POSITION.fullmatch(body)
    if m is None or len(via) < 2 or not via[-2].startswith("qA"):
        return None, "malformed"
    position, _, comment = m.groups()
    tokens = (comment or "").split()
    ids = [i for t in tokens if (i := ID.fullmatch(t))]
    if len(ids) != 1:
        return None, "malformed" if ids else "no_address"
    flags, address = int(ids[0][1], 16), ids[0][2]
    if flags & NO_TRACKING:
        return None, "no_tracking"
    if flags & STEALTH:
        return None, "stealth"
    name = DEVICE_NAME.fullmatch(src)
    originals = {address, name[2] if name else src}  # every address that the line holds
    originals |= {o[1] for t in tokens if (o := ORIGINAL.fullmatch(t))}
    if originals & untracked:
        return None, "ddb_not_tracked"
    alias = pseudonym(address)
    kept = []
    for t in tokens:
        if ID.fullmatch(t):
            kept.append(f"id{ids[0][1]}{alias}")
        elif AIRCRAFT_TOKEN.fullmatch(t):
            kept.append(t)
    receiver = via[-1]
    if d := DEVICE_NAME.fullmatch(receiver):  # a device that sends to the internet what it hears
        originals.add(d[2])
        receiver = d[1] + pseudonym(d[2])
    relay = "RELAY*," if via[0].endswith("*") else ""  # the relay is another aircraft: its name is left out
    out = f"{name[1] if name else 'UNK'}{alias}>{dst},{relay}qAS,{receiver}:/{position} {' '.join(kept)}"
    if any(o in out for o in originals):
        return None, "address_left"
    return "positions", out


def _clean_receiver(src, dst, via, body):
    if DEVICE_NAME.fullmatch(src):
        return None, "malformed"
    head = f"{src}>{dst},TCPIP*,qAC,{via[-1]}:"
    if m := POSITION.fullmatch(body):
        if m[2] != "&":  # the symbol of a gateway
            return None, "other_source"
        return "receivers", f"{head}/{m[1]}"  # the comment is free text
    if m := STATUS.fullmatch(body):
        kept = [t for t in m[2].split() if RECEIVER_TOKEN.fullmatch(t)]
        return ("receivers", f"{head}>{m[1]} {' '.join(kept)}") if kept else (None, "other_source")
    return None, "malformed"


# --- the pseudonyms and the device database -----------------------------------------------------------
class Pseudonyms:
    """address --> 6 hex digits, the same for one UTC day. The key is only in `run_dir` (/run)."""

    def __init__(self, run_dir: Path):
        self.path = run_dir / "key.json"
        self.day, self.key, self.known = None, b"", {}

    def set_day(self, day: str) -> None:
        if day == self.day:
            return
        self.day, self.known = day, {}
        try:
            stored = json.loads(self.path.read_text())
            if stored["day"] == day:
                self.key = bytes.fromhex(stored["key"])
                return
        except (OSError, ValueError, KeyError):
            pass
        self.key = secrets.token_bytes(32)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w") as fh:
            json.dump({"day": day, "key": self.key.hex()}, fh)

    def __call__(self, address: str) -> str:
        alias = self.known.get(address)
        if alias is None:
            alias = hmac.new(self.key, address.encode(), hashlib.sha256).hexdigest()[:6].upper()
            self.known[address] = alias
        return alias


class DeviceDatabase:
    """The devices that OGN's database marks as not tracked: read once a day, the last answer kept on disk."""

    def __init__(self, path: Path, url: str = DDB_URL):
        self.path, self.url = path, url
        self.untracked: frozenset[str] = frozenset()
        self.fetched_at = 0.0
        try:
            stored = json.loads(path.read_text())
            self.untracked, self.fetched_at = frozenset(stored["untracked"]), float(stored["fetched_at"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def usable(self, now: float) -> bool:
        return now - self.fetched_at < DDB_MAX_AGE_S

    def download(self) -> None:
        req = urllib.request.Request(self.url, headers={"User-Agent": f"adele-ogn/{VERSION}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            devices = json.load(r)["devices"]
        if len(devices) < DDB_MIN_DEVICES:
            raise ValueError(f"only {len(devices)} devices")
        untracked = frozenset(d["device_id"].upper() for d in devices if d["tracked"] != "Y")
        now = time.time()
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"fetched_at": now, "devices": len(devices), "untracked": sorted(untracked)}))
        os.replace(tmp, self.path)
        self.untracked, self.fetched_at = untracked, now
        log(f"device database: {len(devices)} devices, {len(untracked)} not tracked")

    def keep_fresh(self, stop: threading.Event) -> None:
        """The loop of a daemon thread: the reader of the feed never waits for a download."""
        while not stop.is_set():
            wait = self.fetched_at + DDB_EVERY_S - time.time()
            if wait <= 0:
                try:
                    self.download()
                    continue
                except Exception as e:  # noqa: BLE001 - any failure: the last answer stays, try again
                    log(f"device database: not read ({type(e).__name__}: {e}), again in {DDB_RETRY_S} s")
                    wait = DDB_RETRY_S
            stop.wait(min(wait, 3600))


# --- the files of one hour --------------------------------------------------------------------------
def hour_name(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H")


def repair(path: Path) -> int:
    """Rewrite a gzip file that a crash may have cut: its complete lines, as one clean member. Returns
    their number. In pieces: an hour in summer is larger than the memory of the service."""
    if not path.exists():
        return 0
    tmp, n, tail = path.with_suffix(".repair"), 0, b""
    with open(path, "rb") as src, gzip.open(tmp, "wb", compresslevel=6) as out:
        d = zlib.decompressobj(31)
        data = src.read(65536)
        while data:
            try:
                text = tail + d.decompress(data)
            except zlib.error:
                break
            cut = text.rfind(b"\n") + 1
            out.write(text[:cut])
            n, tail = n + text.count(b"\n", 0, cut), text[cut:]
            if d.eof:  # the next member: each start of the service adds one
                data, d = d.unused_data or src.read(65536), zlib.decompressobj(31)
            else:
                data = src.read(65536)
    os.replace(tmp, path)
    return n


class Hour:
    """The files of the current hour, in open/. A restart goes on with them; close() moves them to hours/."""

    def __init__(self, folder: Path, name: str):
        self.folder, self.name = folder, name
        self.stats = {"hour": name, "recorder": VERSION, "connected_s": 0.0, "connections": 0, "lines": 0,
                      "positions": 0, "receivers": 0, "dropped": {}}
        try:
            self.stats.update(json.loads(self._path("json").read_text()))
        except (OSError, ValueError):
            pass
        self.dropped = collections.Counter(self.stats["dropped"])
        self.files = {}
        for kind in KINDS:
            p, moved = self._path(kind), self._path(kind, "hours")
            if moved.exists() and not p.exists():  # a crash between the renames of close()
                os.replace(moved, p)
            self.stats[kind] = repair(p)
            self.files[kind] = gzip.open(p, "ab", compresslevel=6)
        self.flushed_at = 0.0
        self.save()

    def _path(self, kind: str, folder: str = "open") -> Path:
        return self.folder / folder / (self.name + (".json" if kind == "json" else f".{kind}.gz"))

    def write(self, kind: str, t: float, line: str) -> None:
        self.files[kind].write(f"{t:.3f} {line}\n".encode())
        self.stats[kind] += 1

    def save(self) -> None:
        self.stats["dropped"] = dict(self.dropped)
        tmp = self._path("json").with_suffix(".tmp")
        tmp.write_text(json.dumps(self.stats))
        os.replace(tmp, self._path("json"))

    def flush(self, now: float) -> None:
        for f in self.files.values():
            f.flush(zlib.Z_SYNC_FLUSH)
        self.save()
        self.flushed_at = now

    def leave(self) -> None:
        """The service stops inside the hour: complete files that stay in open/."""
        for f in self.files.values():
            f.close()
        self.save()

    def close(self) -> None:
        self.leave()
        for kind in (*KINDS, "json"):  # the .json last: it says that the hour is closed
            with open(self._path(kind), "rb") as fh:
                os.fsync(fh.fileno())
            os.replace(self._path(kind), self._path(kind, "hours"))
        s = self.stats
        log(f"{self.name}: connected {s['connected_s']:.0f} s, {s['lines']} lines, {s['positions']} positions, "
            f"{s['receivers']} receiver lines, dropped {s['dropped']}")


# --- the service ----------------------------------------------------------------------------------------
class Recorder:
    def __init__(self, folder: Path, run_dir: Path, host: str = HOST, port: int = PORT, login: str = LOGIN_NAME,
                 min_free_gb: float = 5.0, ddb: DeviceDatabase | None = None, clock=time.time):
        for d in ("open", "hours"):
            (folder / d).mkdir(parents=True, exist_ok=True)
        run_dir.mkdir(parents=True, exist_ok=True)
        self.folder, self.server, self.login, self.min_free = folder, (host, port), login, min_free_gb * 1e9
        self.clock = clock
        self.stop = threading.Event()
        self.pseudonyms = Pseudonyms(run_dir)
        self.ddb = ddb or DeviceDatabase(folder / "ddb.json")
        self.hour: Hour | None = None
        self.disk_checked_at, self.disk_ok = 0.0, True
        self.last_rx = 0.0  # when the current connection last brought data
        for p in sorted((folder / "open").glob("*.json")):  # hours that a stop left open
            if p.stem < hour_name(clock()):
                Hour(folder, p.stem).close()

    def tick(self, now: float) -> None:
        """At least once a second: the change of hour, the flush, the free disk."""
        name = hour_name(now)
        if self.hour is None or name > self.hour.name:  # a clock set back never opens a closed hour again
            if self.hour is not None:
                self.hour.close()
                self.hour = None
            if (self.folder / "hours" / f"{name}.json").exists():
                raise SystemExit(f"the hour {name} is closed already (clock set back?)")
            self.hour = Hour(self.folder, name)
            self.hour.flushed_at = now
            self.pseudonyms.set_day(name[:10])
        elif now - self.hour.flushed_at >= FLUSH_S:
            self.hour.flush(now)
        if abs(now - self.disk_checked_at) >= 60:
            ok = shutil.disk_usage(self.folder).free >= self.min_free
            if ok != self.disk_ok:
                log("free disk: " + ("enough again" if ok else f"below {self.min_free / 1e9:g} GB, nothing is recorded"))
            self.disk_checked_at, self.disk_ok = now, ok

    def handle(self, raw: bytes, now: float) -> None:
        if not raw or raw.startswith(b"#"):
            return
        self.hour.stats["lines"] += 1
        kind, out = clean(raw.decode("utf-8", errors="replace"), self.ddb.untracked, self.pseudonyms)
        if kind is None:
            self.hour.dropped[out] += 1
        else:
            self.hour.write(kind, now, out)

    def session(self) -> None:
        """One connection, until it fails or the recorder must stop."""
        with socket.create_connection(self.server, timeout=20) as sock:
            sock.sendall(f"user {self.login} pass -1 vers adele-ogn {VERSION} filter {AREA}\r\n".encode())
            sock.settimeout(1.0)
            now = self.clock()
            self.tick(now)
            self.hour.stats["connections"] += 1
            self.last_rx = sent_at = now
            buf = b""
            while not self.stop.is_set() and self.disk_ok and self.ddb.usable(now):
                try:
                    chunk = sock.recv(65536)
                    if not chunk:
                        raise ConnectionError("closed by the server")
                except TimeoutError:
                    chunk = b""
                now = self.clock()
                self.tick(now)
                if chunk:
                    # the silent time before a failure does not count as connected; the time before
                    # the change of the hour does not count in the new one
                    self.hour.stats["connected_s"] += min(max(now - self.last_rx, 0.0), now % 3600)
                    self.last_rx = now
                    *lines, buf = (buf + chunk).split(b"\n")
                    for raw in lines:
                        self.handle(raw.rstrip(b"\r"), now)
                    if len(buf) > 65536:
                        raise ConnectionError("no end of line in 64 kB")
                elif now - self.last_rx > SILENT_S:
                    raise ConnectionError(f"silent for {SILENT_S} s")
                if now - sent_at > KEEPALIVE_S:
                    sock.sendall(b"#keepalive\r\n")
                    sent_at = now

    def pause(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self.stop.is_set() and (left := end - time.monotonic()) > 0:
            self.stop.wait(min(left, 1.0))
            self.tick(self.clock())

    def run(self) -> None:
        threading.Thread(target=self.ddb.keep_fresh, args=(self.stop,), daemon=True).start()
        failures = 0
        try:
            self.tick(self.clock())
            while not self.stop.is_set():
                if not self.disk_ok or not self.ddb.usable(self.clock()):
                    self.pause(5)
                    continue
                began = time.monotonic()
                try:
                    self.session()
                except OSError as e:
                    failures = 0 if time.monotonic() - began > 120 else failures + 1
                    wait = BACKOFF_S[min(failures, len(BACKOFF_S) - 1)]
                    log(f"connection: {type(e).__name__}: {e}; again in {wait} s")
                    self.pause(wait)
        finally:
            if self.hour is not None:
                self.hour.leave()


def main() -> None:
    p = argparse.ArgumentParser(description="Record the OGN feed over Switzerland, one set of files per UTC hour.")
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--run-dir", type=Path, required=True, help="in memory (/run): holds the key of the day")
    p.add_argument("--login", default=LOGIN_NAME, help="two clients must not use the same name")
    p.add_argument("--min-free-gb", type=float, default=5.0)
    p.add_argument("--seconds", type=float, help="stop after this time (a test)")
    a = p.parse_args()
    r = Recorder(a.dir, a.run_dir, login=a.login, min_free_gb=a.min_free_gb)
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: r.stop.set())
    if a.seconds:
        t = threading.Timer(a.seconds, r.stop.set)
        t.daemon = True
        t.start()
    log(f"adele-ogn {VERSION}: {HOST}:{PORT}, {AREA}, files in {a.dir}")
    r.run()
    log("stopped")


if __name__ == "__main__":
    sys.exit(main())
