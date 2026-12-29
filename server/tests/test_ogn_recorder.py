"""datasets/ogn_aprs_ch/recorder.py on synthetic lines and against a small APRS server on localhost: what is
dropped, that no original address reaches the disk, the change of hour, restarts and crashes. No network."""
from __future__ import annotations

import datetime as dt
import gzip
import importlib.util
import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "datasets" / "ogn_aprs_ch"
T0 = dt.datetime(2026, 7, 1, 10, 59, 58, tzinfo=dt.timezone.utc).timestamp()  # two seconds before an hour ends
HOUR = 3600


@pytest.fixture(scope="module")
def rec():
    spec = importlib.util.spec_from_file_location("ogn_recorder", FOLDER / "recorder.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Ddb:
    """A device database without a download."""

    def __init__(self, untracked=(), ok=True):
        self.untracked, self.ok = frozenset(untracked), ok

    def usable(self, now):
        return self.ok

    def keep_fresh(self, stop):
        pass


def flarm(address="DDA5BA", flags="06", name=None, path="qAS,LFMX", extra="", at="105958"):
    return (f"{name or 'FLR' + address}>OGFLR,{path}:/{at}h4615.41N/00700.03E'342/049/A=005524 !W66! "
            f"id{flags}{address} -454fpm -1.1rot 8.8dB 0e +51.2kHz gps4x5{extra}")


def alias(address):
    return "F" + address[:5][::-1]  # a stand-in for the HMAC


RECEIVER_POSITION = "LKHS>OGNSDR,TCPIP*,qAC,GLIDERN2:/211635h4902.45NI01429.51E&000/000/A=001689 Antenna of Jane Doe"
RECEIVER_STATUS = ("LKHS>OGNSDR,TCPIP*,qAC,GLIDERN3:>211635h v0.2.6.ARM CPU:0.2 RAM:777.7/972.2MB NTP:3.1ms/-3.8ppm 4.902V "
                   "0.583A +33.6C 14/16Acfts[1h] RF:+62-0.8ppm/+33.66dB/+19.4dB@10km[112619]/+25.0dB@10km[8/15]")


# --- one line ---------------------------------------------------------------------------------------
def test_a_flarm_position_is_kept_with_a_new_address(rec):
    kind, out = rec.clean(flarm(), frozenset(), alias)
    a = alias("DDA5BA")
    assert kind == "positions"
    assert out == (f"FLR{a}>OGFLR,qAS,LFMX:/105958h4615.41N/00700.03E'342/049/A=005524 !W66! id06{a} -454fpm -1.1rot "
                   "8.8dB 0e +51.2kHz gps4x5")


@pytest.mark.parametrize("line, reason", [
    (flarm(flags="46"), "no_tracking"),
    (flarm(flags="86"), "stealth"),
    (flarm(address="ABC123"), "ddb_not_tracked"),
    (flarm(extra=" rABC123"), "ddb_not_tracked"),  # only the original address is in the database
    (flarm(name="ICAABC123"), "ddb_not_tracked"),  # only the callsign is
    (flarm().replace(" id06DDA5BA", ""), "no_address"),
    (flarm(extra=" id06DDA5BB"), "malformed"),
    (flarm(path="TCPIP*,qAC,GLIDERN1"), "not_by_radio"),
    (flarm().replace("/A=005524", "/A=0055FLRDDD001>OGNFNT,qAS,X:/105958h"), "malformed"),  # two lines in one
    ("FLRDDA5BA>OGFLR7,qAS,LFMX:>105958h Pilot=\"Jane Doe\" Reg=HB-1234", "status_line"),
    ("FNT1103CE>OGNFNT,qAS,Alp:/105958h4615.41N/00700.03E_292/005g010t030h00b65526 id1E1103CE", "weather_station"),
    (flarm().replace("OGFLR", "OGADSB"), "other_source"),
    ("something else", "malformed"),
    ("LKHS>OGNSDR,TCPIP*,qAC,GLIDERN3:>211635h hello from Jane", "other_source"),
    ("HB9XYZ>APRS,TCPIP*,qAC,T2X:/211635h4902.45N/01429.51E-Jane at home", "malformed"),
])
def test_what_is_dropped(rec, line, reason):
    assert rec.clean(line, frozenset({"ABC123"}), alias) == (None, reason)


def test_no_original_address_and_no_unknown_word_is_left(rec):
    line = flarm(path="FLRDDDD33*,qAS,FNT1103CE", extra=" s6.01 h03 rDDACC4 +5.0dBm 123mAGL hearD7EA FNT11 Jane")
    kind, out = rec.clean(line, frozenset(), alias)
    assert kind == "positions"
    for word in ("DDA5BA", "DDDD33", "1103CE", "DDACC4", "D7EA", "FNT11 ", "Jane"):
        assert word not in out
    assert "RELAY*,qAS,FNT" + alias("1103CE") in out and out.endswith("s6.01 h03 +5.0dBm 123mAGL")


def test_a_line_that_still_holds_an_original_address_is_dropped(rec):
    # the altitude happens to read like the address: rare, and dropped rather than explained
    assert rec.clean(flarm(address="005524"), frozenset(), alias) == (None, "address_left")


def test_receiver_lines_keep_name_position_and_technical_fields(rec):
    assert rec.clean(RECEIVER_POSITION, frozenset(), alias) == (
        "receivers", "LKHS>OGNSDR,TCPIP*,qAC,GLIDERN2:/211635h4902.45NI01429.51E&000/000/A=001689")
    kind, out = rec.clean(RECEIVER_STATUS, frozenset(), alias)
    assert kind == "receivers" and "14/16Acfts[1h]" in out and "v0.2.6.ARM" in out and "RAM" not in out


# --- the pseudonyms ---------------------------------------------------------------------------------
def test_a_pseudonym_lasts_one_utc_day_and_survives_a_restart(rec, tmp_path):
    p = rec.Pseudonyms(tmp_path)
    p.set_day("2026-07-01")
    first = p("DDA5BA")
    assert re.fullmatch("[0-9A-F]{6}", first) and first != "DDA5BA" and p("DDA5BB") != first
    again = rec.Pseudonyms(tmp_path)
    again.set_day("2026-07-01")
    assert again("DDA5BA") == first
    assert (tmp_path / "key.json").stat().st_mode & 0o077 == 0
    again.set_day("2026-07-02")
    assert again("DDA5BA") != first
    assert "2026-07-01" not in (tmp_path / "key.json").read_text()  # the key of the day before is gone


# --- the files ---------------------------------------------------------------------------------------
def make(rec, tmp_path, now, **kw):
    clock = kw.pop("clock", lambda: now)
    kw.setdefault("ddb", Ddb())
    kw.setdefault("min_free_gb", 0)
    return rec.Recorder(tmp_path / "ogn", tmp_path / "run", clock=clock, **kw)


def read(tmp_path, hour, kind="positions", folder="hours"):
    return gzip.open(tmp_path / "ogn" / folder / f"{hour}.{kind}.gz", "rt").read().splitlines()


def stats(tmp_path, hour, folder="hours"):
    return json.loads((tmp_path / "ogn" / folder / f"{hour}.json").read_text())


def feed(r, t, n):
    """Line number n, readable again in the file: its climb."""
    r.tick(t)
    r.handle(flarm(extra=f" +{n:03d}fpm").encode(), t)


def numbers(lines):
    return [int(re.search(r"\+(\d{3})fpm", ln)[1]) for ln in lines]


def test_no_line_is_lost_or_doubled_at_the_change_of_hour(rec, tmp_path):
    r = make(rec, tmp_path, T0)
    for n in range(40):  # ten lines a second, from 2 s before the hour to 2 s after it
        feed(r, T0 + n / 10, n)
    assert numbers(read(tmp_path, "2026-07-01T10")) == list(range(20))
    assert not list((tmp_path / "ogn" / "open").glob("2026-07-01T10*"))
    r.hour.leave()
    assert numbers(read(tmp_path, "2026-07-01T11", folder="open")) == list(range(20, 40))
    s = stats(tmp_path, "2026-07-01T10")
    assert (s["lines"], s["positions"], s["receivers"], s["dropped"]) == (20, 20, 0, {})
    assert float(read(tmp_path, "2026-07-01T10")[0].split()[0]) == pytest.approx(T0, abs=0.001)


def test_a_restart_within_the_hour_goes_on_with_the_same_files(rec, tmp_path):
    t = T0 - 600
    r = make(rec, tmp_path, t)
    feed(r, t, 1)
    r.handle(flarm(flags="46").encode(), t)
    r.hour.leave()  # SIGTERM
    r = make(rec, tmp_path, t + 5)
    feed(r, t + 5, 2)
    r.handle(flarm(flags="46").encode(), t + 5)
    r.tick(T0 + 5)
    lines = read(tmp_path, "2026-07-01T10")
    assert numbers(lines) == [1, 2]
    assert len({re.search("id06(.{6})", ln)[1] for ln in lines}) == 1  # the same pseudonym
    s = stats(tmp_path, "2026-07-01T10")
    assert (s["positions"], s["lines"], s["dropped"]) == (2, 4, {"no_tracking": 2})


def test_a_crash_loses_only_what_was_not_flushed(rec, tmp_path):
    t = T0 - 600
    r = make(rec, tmp_path, t)
    for n in range(100):
        feed(r, t, n)
    r.hour.flush(t)
    p = tmp_path / "ogn" / "open" / "2026-07-01T10.positions.gz"
    whole = p.read_bytes()  # no end of the gzip member: as after a kill
    for f in r.hour.files.values():
        f.close()
    p.write_bytes(whole[:-3])  # and cut in the last bytes
    r = make(rec, tmp_path, t + 60)
    feed(r, t + 60, 200)
    r.tick(T0 + 5)
    got = numbers(read(tmp_path, "2026-07-01T10"))
    assert got[:98] == list(range(98)) and got[-1] == 200 and len(got) == len(set(got))
    assert stats(tmp_path, "2026-07-01T10")["positions"] == len(got)


def test_an_hour_left_open_by_a_stop_is_closed_at_the_next_start(rec, tmp_path):
    r = make(rec, tmp_path, T0)
    feed(r, T0, 7)
    r.hour.leave()
    make(rec, tmp_path, T0 + 5 * HOUR)
    assert numbers(read(tmp_path, "2026-07-01T10")) == [7]


def test_a_crash_between_the_renames_of_an_hour(rec, tmp_path):
    r = make(rec, tmp_path, T0)
    feed(r, T0, 7)
    r.hour.leave()
    f = tmp_path / "ogn"
    (f / "open" / "2026-07-01T10.positions.gz").rename(f / "hours" / "2026-07-01T10.positions.gz")
    make(rec, tmp_path, T0 + 5 * HOUR)
    assert numbers(read(tmp_path, "2026-07-01T10")) == [7] and stats(tmp_path, "2026-07-01T10")["positions"] == 1


def test_a_closed_hour_is_never_opened_again(rec, tmp_path):
    r = make(rec, tmp_path, T0)
    feed(r, T0, 1)
    feed(r, T0 + 3, 2)
    feed(r, T0, 3)  # the clock is set back: the line goes to the hour that is open
    r.hour.leave()
    assert numbers(read(tmp_path, "2026-07-01T11", folder="open")) == [2, 3]
    with pytest.raises(SystemExit):
        make(rec, tmp_path, T0).tick(T0)
    assert numbers(read(tmp_path, "2026-07-01T10")) == [1]


# --- the connection ------------------------------------------------------------------------------------
class AprsServer:
    """Each item of `scripts` serves one connection: the lines to send, then the connection is closed,
    except for the last one, which stays open."""

    def __init__(self, scripts):
        self.logins, self.scripts = [], scripts
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        self.open = []
        for i, lines in enumerate(self.scripts):
            c, _ = self.sock.accept()
            self.logins.append(c.recv(1000).decode())
            c.sendall(b"# aprsc 2.1.19\r\n" + b"".join(ln.encode() + b"\r\n" for ln in lines))
            if i < len(self.scripts) - 1:
                c.sendall(flarm(extra=" +999fpm").encode()[:50])  # half a line, then the end
                c.close()
            else:
                self.open.append(c)


def run_until(r, done, seconds=15):
    t = threading.Thread(target=r.run, daemon=True)
    t.start()
    end = time.time() + seconds
    while not done() and time.time() < end:
        time.sleep(0.02)
    ok = done()
    r.stop.set()
    t.join(5)
    assert ok and not t.is_alive()


def test_it_connects_again_and_loses_no_whole_line(rec, tmp_path, monkeypatch):
    monkeypatch.setattr(rec, "BACKOFF_S", (0.05,))
    lines = [flarm(extra=f" +{n:03d}fpm") for n in range(9)]
    srv = AprsServer([lines[:3], lines[3:6], [*lines[6:], RECEIVER_POSITION, RECEIVER_STATUS]])
    r = make(rec, tmp_path, 0, clock=time.time, host="127.0.0.1", port=srv.port)
    run_until(r, lambda: r.hour is not None and r.hour.stats["receivers"] == 2)
    hour = r.hour.name
    assert numbers(read(tmp_path, hour, folder="open")) == list(range(9))
    assert len(read(tmp_path, hour, "receivers", folder="open")) == 2
    assert stats(tmp_path, hour, "open")["connections"] == 3
    assert len(srv.logins) == 3 and all(re.fullmatch(r"user \w{1,9} pass -1 vers adele-ogn [\d.]+ filter a/[\d./]+\r\n", x)
                                        for x in srv.logins)


def test_a_silent_connection_is_opened_again(rec, tmp_path, monkeypatch):
    monkeypatch.setattr(rec, "BACKOFF_S", (0.05,))
    monkeypatch.setattr(rec, "SILENT_S", 0.5)
    srv = AprsServer([[]])
    r = make(rec, tmp_path, 0, clock=time.time, host="127.0.0.1", port=srv.port)
    r.tick(time.time())
    with pytest.raises(ConnectionError, match="silent"):
        r.session()
    assert r.hour.stats["connected_s"] < 0.5


@pytest.mark.parametrize("kw", [{"ddb": Ddb(ok=False)}, {"min_free_gb": 1e9}])
def test_without_a_device_database_or_free_disk_it_does_not_connect(rec, tmp_path, kw):
    srv = AprsServer([[flarm()]])
    r = make(rec, tmp_path, 0, clock=time.time, host="127.0.0.1", port=srv.port, **kw)
    t = threading.Thread(target=r.run, daemon=True)
    t.start()
    time.sleep(0.5)
    r.stop.set()
    t.join(5)
    assert srv.logins == [] and r.hour.stats["connected_s"] == 0


# --- the device database --------------------------------------------------------------------------------
def test_the_device_database_is_kept_when_an_answer_is_bad(rec, tmp_path, monkeypatch):
    path, answer = tmp_path / "ddb.json", tmp_path / "answer.json"
    monkeypatch.setattr(rec, "DDB_MIN_DEVICES", 2)
    d = rec.DeviceDatabase(path, url=answer.as_uri())
    assert not d.usable(time.time())
    answer.write_text(json.dumps({"devices": [{"device_id": "abc123", "tracked": "N"}, {"device_id": "DDA5BA", "tracked": "Y"}]}))
    d.download()
    assert d.untracked == {"ABC123"} and d.usable(time.time())
    answer.write_text(json.dumps({"devices": []}))
    with pytest.raises(ValueError):
        d.download()
    assert d.untracked == {"ABC123"}
    again = rec.DeviceDatabase(path, url=answer.as_uri())
    assert again.untracked == {"ABC123"} and again.usable(time.time()) and not again.usable(time.time() + 8 * 86_400)
