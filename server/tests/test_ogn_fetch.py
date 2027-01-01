"""datasets/ogn_aprs_ch/fetch.py on files that the recorder wrote from synthetic lines, alone and through the
server's ingestion: units, late lines, each hour read once, the alarm when the recorder stopped. No network."""
from __future__ import annotations

import datetime as dt
import importlib.util
import re
import shutil
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from adele_server import ingest
from adele_server.catalog import load_catalog, load_dataset
from test_ogn_recorder import RECEIVER_POSITION, RECEIVER_STATUS, Ddb, flarm, rec  # noqa: F401

FOLDER = Path(__file__).resolve().parents[2] / "datasets" / "ogn_aprs_ch"
UTC = dt.timezone.utc
H10 = dt.datetime(2026, 7, 1, 10, tzinfo=UTC)
FANET = "FNT1103CE>OGNFNT,qAS,FNB110001:/{at}h4657.94N/00801.00Eg355/002/A=001042 !W10! id1E1103CE -250fpm"


def at(hour, minute=0, second=0, day=1):
    return dt.datetime(2026, 7, day, hour, minute, second, tzinfo=UTC)


@pytest.fixture
def recorded(rec, tmp_path):  # noqa: F811
    """Three closed hours: 10 with traffic, 11 with receivers only, 12 without a connection."""
    r = rec.Recorder(tmp_path / "ogn", tmp_path / "run", min_free_gb=0, ddb=Ddb(), clock=lambda: at(10).timestamp())

    def send(when, line, connected=0.0):
        t = when.timestamp()
        r.tick(t)
        r.hour.stats["connected_s"] += connected
        if line:
            r.handle(line.encode(), t)

    send(at(10, 0, 1), flarm(at="095959", extra=" 123mAGL"), 1800)  # sent in the hour before
    send(at(10, 0, 3), flarm(at="100001"))
    send(at(10, 0, 3), flarm(at="100001", path="qAS,Letzi"))  # the same fix, heard by another station
    send(at(10, 5), FANET.format(at="100455"), 1800)
    send(at(10, 6), flarm(flags="46", at="100559"))
    send(at(11, 1), RECEIVER_POSITION.replace("211635", "110050"), 3600)
    send(at(11, 1), RECEIVER_STATUS.replace("211635", "110050"))
    send(at(12, 1), None)
    r.tick(at(13).timestamp())
    r.hour.leave()
    return tmp_path / "ogn" / "hours"


@pytest.fixture
def mod(recorded, monkeypatch):
    spec = importlib.util.spec_from_file_location("ogn_fetch", FOLDER / "fetch.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "HOURS", recorded)
    return m


def test_units_and_columns(mod):
    p = mod.fetch(H10, at(11))["positions"]
    a, b, c, d = p.to_dict("records")
    assert (a["valid_at"], a["received_at"], a["received_hour"]) == (at(9, 59, 59), at(10, 0, 1), H10)
    assert (a["altitude"], a["height_above_ground"], a["climb"], a["turn_rate"]) == (1683.7, 123, -2.31, -3.3)
    assert (a["ground_speed"], a["track"], a["signal_quality"], a["error_count"]) == (90.7, 342, 8.8, 0)
    assert (a["aircraft_type"], a["address_type"], a["protocol"], a["receiver"]) == ("glider", "flarm", "flarm", "LFMX")
    assert a["latitude"] == pytest.approx(46.256933, abs=1e-6) and a["longitude"] == pytest.approx(7.0006, abs=1e-6)
    assert a["device"] == b["device"] == c["device"] != "DDA5BA" and re.fullmatch("[0-9A-F]{6}", a["device"])
    assert (b["valid_at"], b["seq"], c["seq"], c["receiver"]) == (c["valid_at"], 1, 2, "Letzi")
    assert (d["aircraft_type"], d["protocol"], d["altitude"], d["climb"]) == ("paraglider", "fanet", 317.6, -1.27)
    assert d["turn_rate"] != d["turn_rate"] and d["receiver"] == "FNB110001"  # no turn rate on the line: null


def test_suspect_rows_are_marked_and_kept(mod):
    def rows(*r):
        return pd.DataFrame(r, columns=["device", "aircraft_type", "ground_speed", "altitude", "climb"])

    # A: one type. B: no type has 70 % of the rows. C: 7 of 10 rows are of one type, only the others are marked
    got = mod._suspect(rows(("A", "glider", 100.0, 1000.0, 2.0), ("A", "glider", 100.0, 65300.0, 2.0), ("A", "glider", None, None, None),
                            ("B", "glider", 100.0, 1000.0, 2.0), ("B", "drone", 100.0, 1000.0, 2.0), ("B", "unknown", 1300.0, 1000.0, 2.0),
                            *[("C", "glider", 100.0, 1000.0, 2.0)] * 6, ("C", "glider", 100.0, 1000.0, -50.79),
                            ("C", "drone", 100.0, 1000.0, 2.0), ("C", "unknown", 1300.0, 1000.0, 2.0), ("C", "airship", 100.0, 1000.0, 2.0)))
    assert list(got) == [None, "impossible_value", None, *["changing_type"] * 3, *[None] * 6, "impossible_value", *["other_type"] * 3]


def test_receivers_and_recording(mod):
    t = mod.fetch(H10, at(14))
    pos, status = t["receivers"].to_dict("records")
    assert (pos["receiver"], pos["valid_at"], pos["altitude"]) == ("LKHS", at(11, 0, 50), 514.8)
    assert (status["version"], status["aircraft_now"], status["aircraft_last_hour"], status["noise"]) == ("0.2.6", 14, 16, 33.66)
    r = t["recording"].set_index("received_hour")
    assert list(r["connected_s"]) == [3600, 3600, 0] and list(r["positions"]) == [4, 0, 0]
    assert list(r["opted_out"]) == [1, 0, 0] and list(r["receivers"]) == [0, 2, 0] and list(r["lines"]) == [5, 2, 0]


@pytest.mark.parametrize("stamp, received, want", [
    ("235958h", at(0, 0, 1, day=2), at(23, 59, 58)),  # sent before midnight, received after it
    ("000002h", at(23, 59, 59), at(0, 0, 2, day=2)),  # a clock that is ahead
    ("011030z", at(10, 31), at(10, 30)),
])
def test_the_day_of_a_time_without_date(mod, stamp, received, want):
    assert mod._seconds(stamp, received.timestamp()) == want.timestamp()


def test_an_hour_that_is_not_closed_is_not_read(mod, recorded):
    (recorded / "2026-07-01T10.json").unlink()
    assert mod.fetch(H10, at(11))["positions"].empty


def test_it_fails_when_the_recorder_stopped(mod, monkeypatch):
    now = dt.datetime.now(UTC)
    with pytest.raises(RuntimeError, match="last closed hour: 2026-07-01 12:00 UTC"):
        mod.fetch(now - dt.timedelta(days=1), now + dt.timedelta(hours=1))
    monkeypatch.setattr(mod, "ALIVE_HOURS", 10**6)
    mod.fetch(now - dt.timedelta(days=1), now + dt.timedelta(hours=1))


@pytest.fixture
def served(env, recorded):
    """The dataset in a server of the tests: fetch.py reads `recorded` and runs in the test's Python."""
    cfg, _, _ = env
    folder = cfg.datasets_dirs[0] / "ogn_aprs_ch"
    folder.mkdir()
    shutil.copy(FOLDER / "datapackage.yaml", folder)
    src = (FOLDER / "fetch.py").read_text()
    src = re.sub(r"\A# /// script\n.*?# ///\n", "", src, flags=re.S)
    assert src.count('Path("/var/lib/adele-ogn/hours")') == 1
    (folder / "fetch.py").write_text(src.replace('Path("/var/lib/adele-ogn/hours")', f"Path({str(recorded)!r})"))
    catalog = load_catalog(cfg.datasets_dirs)
    return cfg, catalog, catalog["ogn_aprs_ch"]


def test_each_hour_is_stored_once(served):
    cfg, catalog, ds = served
    out = ingest.fetch_window(cfg, catalog, ds, at(0), at(0, day=2))
    assert out.ok and out.rows == 4 + 2 + 3 and out.problems == [], out
    again = ingest.fetch_window(cfg, catalog, ds, at(0), at(0, day=2))
    assert again.ok and again.rows_changed == 0
    con = duckdb.connect()
    f = cfg.data_dir / "ogn_aprs_ch" / "positions" / "*.parquet"
    assert con.execute(f"SELECT count(*), count(DISTINCT (device, valid_at)), count(suspect) FROM '{f}'").fetchone() == (4, 3, 0)


def test_the_descriptor_is_valid():
    ds = load_dataset(FOLDER)
    assert ds.id == "ogn_aprs_ch" and list(ds.tables) == ["positions", "receivers", "recording"]
