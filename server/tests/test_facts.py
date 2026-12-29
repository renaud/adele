"""The facts of a table (rows, coverage, resolution periods) are computed per partition file (D37)."""
from __future__ import annotations

import datetime as dt
import os
import random
import threading
import time

import duckdb
import pytest
import yaml

from adele_server import render, storage
from adele_server.catalog import load_catalog
from adele_server.engine import iso_duration

UTC = dt.timezone.utc
H, Q = dt.timedelta(hours=1), dt.timedelta(minutes=15)


def utc(*args):
    return dt.datetime(*args, tzinfo=UTC)


def whole_table(data_dir, t):
    """The resolution periods, row by row over the whole table."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    out, ends = [], {}
    for zone, at, step in con.execute(f"SELECT zone, delivery_start, resolution FROM ({storage.select_sql(data_dir, t)}) "
                                      "ORDER BY ALL").fetchall():
        p, end = (out[-1], ends[zone]) if out and out[-1]["series"] == zone else (None, None)
        if p is None or p["resolution"] != iso_duration(step) or at < end:
            out.append({"series": zone, "resolution": iso_duration(step), "first": at, "last": at, "gaps": 0,
                        "longest_gap": None})
        else:
            p["last"] = at
            if at > end:
                p["gaps"] += 1
                if p["longest_gap"] is None or at - end > p["longest_gap"][1] - p["longest_gap"][0]:
                    p["longest_gap"] = (end, at)
        ends[zone] = at + step
    return out


def write(data_dir, t, rows):
    """(zone, delivery_start, resolution, price), or with fetched_at and superseded_at, into one file per month."""
    d = storage.table_dir(data_dir, t)
    d.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    types = {"zone": "VARCHAR", "delivery_start": "TIMESTAMPTZ", "resolution": "INTERVAL", "price": "DOUBLE"}
    if t.versioned:
        types |= {"fetched_at": "TIMESTAMPTZ", "superseded_at": "TIMESTAMPTZ"}
    for month in sorted({r[1].strftime("%Y-%m") for r in rows}):
        con.execute(f"CREATE OR REPLACE TABLE x ({', '.join(f'{c} {ty}' for c, ty in types.items())})")
        con.executemany(f"INSERT INTO x VALUES ({', '.join('?' * len(types))})",
                        [r for r in rows if r[1].strftime("%Y-%m") == month])
        con.execute(f"COPY x TO '{d / (month + '.parquet')}' (FORMAT parquet)")


def hours(zone, start, end, step, skip=()):
    out, at = [], start
    while at < end:
        if at not in skip:
            out.append((zone, at, step, 1.0))
        at += step
    return out


@pytest.fixture
def table(env):
    cfg, catalog, _ = env
    return cfg, catalog, catalog["test_prices"].tables["prices"]


CASES = {
    "one resolution over three months": hours("A", utc(2026, 1, 30), utc(2026, 3, 2), H),
    "a change at the border of a month":
        hours("A", utc(2026, 1, 30), utc(2026, 2, 1), H) + hours("A", utc(2026, 2, 1), utc(2026, 2, 2), Q),
    "a change inside a month":
        hours("A", utc(2026, 1, 30), utc(2026, 2, 10), H) + hours("A", utc(2026, 2, 10), utc(2026, 2, 11), Q),
    "a gap at the border": hours("A", utc(2026, 1, 30), utc(2026, 2, 3), H, skip=[utc(2026, 2, 1)]),
    "a gap before the border": hours("A", utc(2026, 1, 30), utc(2026, 2, 3), H, skip=[utc(2026, 1, 31, 23)]),
    "a month without a series":
        hours("A", utc(2026, 1, 1), utc(2026, 4, 1), H) + hours("B", utc(2026, 1, 1), utc(2026, 2, 1), H)
        + hours("B", utc(2026, 3, 1), utc(2026, 4, 1), H),
    "a gap and a change together":
        hours("A", utc(2026, 1, 30), utc(2026, 1, 31), H) + hours("A", utc(2026, 2, 5), utc(2026, 2, 6), Q),
    "an overlap inside a month":
        hours("A", utc(2026, 1, 30), utc(2026, 1, 31), H) + [("A", utc(2026, 1, 30, 23, 30), H, 1.0)],
    "an overlap at the border":
        hours("A", utc(2026, 1, 30), utc(2026, 2, 1), H, skip=[utc(2026, 1, 31, 23)])
        + [("A", utc(2026, 1, 31, 23, 30), H, 1.0), ("A", utc(2026, 2, 1), H, 1.0)],
}
EXPECTED = {  # (resolution, gaps) of each period
    "one resolution over three months": [("PT1H", 0)],
    "a change at the border of a month": [("PT1H", 0), ("PT15M", 0)],
    "a change inside a month": [("PT1H", 0), ("PT15M", 0)],
    "a gap at the border": [("PT1H", 1)],
    "a gap before the border": [("PT1H", 1)],
    "a month without a series": [("PT1H", 0), ("PT1H", 1)],
    "a gap and a change together": [("PT1H", 0), ("PT15M", 0)],
    "an overlap inside a month": [("PT1H", 0), ("PT1H", 0)],
    "an overlap at the border": [("PT1H", 1), ("PT1H", 0)],
}


@pytest.mark.parametrize("name", CASES)
def test_the_periods_of_the_files_join_into_those_of_the_table(table, name):
    cfg, _, t = table
    write(cfg.data_dir, t, CASES[name])
    periods = render.table_facts(cfg.data_dir, t).periods
    assert [(p["resolution"], p["gaps"]) for p in periods] == EXPECTED[name]
    assert periods == whole_table(cfg.data_dir, t)


def test_a_resolution_as_text_is_a_field_like_any_other(env):
    """ebas_aerosol has a text (PT59M or PT1H): the list of all datasets answered 500 because of it."""
    cfg, _, _ = env
    path = cfg.datasets_dir / "test_prices" / "datapackage.yaml"
    path.write_text(path.read_text().replace("{name: resolution, type: duration}", "{name: resolution, type: string}"))
    catalog = load_catalog(cfg.datasets_dir)
    t = catalog["test_prices"].tables["prices"]
    d = storage.table_dir(cfg.data_dir, t)
    d.mkdir(parents=True)
    duckdb.sql(f"""COPY (SELECT 'A' AS zone, TIMESTAMPTZ '2026-01-01 00:30:00+00' AS delivery_start,
                                'PT59M' AS resolution, 1.0::DOUBLE AS price)
                   TO '{d / "2026-01.parquet"}' (FORMAT parquet)""")
    facts = render.table_facts(cfg.data_dir, t)
    assert (facts.rows, facts.first, facts.periods) == (1, utc(2026, 1, 1, 0, 30), [])
    assert "test_prices | Synthetic prices | ? | 2026-01-01 00:30Z" in render.render_list(cfg, catalog)


@pytest.mark.parametrize("seed", range(5))
def test_the_same_for_random_gaps_and_changes_with_old_versions(env, tmp_path, seed):
    cfg, _, _ = env
    path = cfg.datasets_dir / "test_prices" / "datapackage.yaml"
    d = yaml.safe_load(path.read_text())
    d["adele"]["revisions"] = "append-only"
    path.write_text(yaml.safe_dump(d))
    t = load_catalog(cfg.datasets_dir)["test_prices"].tables["prices"]
    rnd, rows = random.Random(seed), []
    for zone in "AB":
        at, step = utc(2026, 1, 25), H
        while at < utc(2026, 4, 5):
            if rnd.random() < 0.01:
                step = Q if step == H else H
            if rnd.random() > 0.01:
                if rnd.random() < 0.1:  # an older version, with another resolution: it must not count
                    rows.append((zone, at, 2 * H, 1.0, utc(2026, 5, 1), utc(2026, 5, 2)))
                rows.append((zone, at, step, 2.0, utc(2026, 5, 2), None))
            at += step
    write(cfg.data_dir, t, rows)
    f = render.table_facts(cfg.data_dir, t)
    assert f.periods == whole_table(cfg.data_dir, t) and len(f.periods) > 20 and sum(p["gaps"] for p in f.periods) > 5
    latest = [r for r in rows if r[5] is None]
    assert (f.rows, f.versions) == (len(latest), len(rows))
    assert (f.first, f.last) == (min(r[1] for r in latest), max(r[1] for r in latest))


@pytest.fixture
def computed(monkeypatch):
    """The files that were computed."""
    seen, real = [], storage.file_facts
    monkeypatch.setattr(storage, "file_facts", lambda con, d, t, p: seen.append(p.name) or real(con, d, t, p))
    return seen


def test_only_the_files_that_changed_are_computed_again(table, computed):
    cfg, _, t = table
    write(cfg.data_dir, t, hours("A", utc(2026, 1, 30), utc(2026, 4, 2), H))
    assert render.table_facts(cfg.data_dir, t).rows == 62 * 24
    assert computed == ["2026-01.parquet", "2026-02.parquet", "2026-03.parquet", "2026-04.parquet"]
    render.table_facts(cfg.data_dir, t)
    assert len(computed) == 4
    time.sleep(0.01)
    write(cfg.data_dir, t, hours("A", utc(2026, 4, 1), utc(2026, 4, 4), H))  # as a fetch: the last month again
    assert render.table_facts(cfg.data_dir, t).rows == 64 * 24
    assert computed[4:] == ["2026-04.parquet"]
    os.remove(storage.table_dir(cfg.data_dir, t) / "2026-01.parquet")
    f = render.table_facts(cfg.data_dir, t)
    assert (f.rows, f.first) == (62 * 24, utc(2026, 2, 1)) and len(computed) == 5


def test_lists_at_the_same_time_compute_once(table, computed):
    cfg, catalog, t = table
    write(cfg.data_dir, t, hours("A", utc(2026, 1, 30), utc(2026, 4, 2), H))
    out: list = []
    ths = [threading.Thread(target=lambda: out.append(render.render_list(cfg, catalog))) for _ in range(6)]
    for th in ths:
        th.start()
    for th in ths:
        th.join(20)
    assert len(set(out)) == 1 and len(out) == 6 and len(computed) == 4


def test_list_and_describe_open_no_connection_without_limits(table, monkeypatch):
    cfg, catalog, t = table
    write(cfg.data_dir, t, hours("A", utc(2026, 1, 30), utc(2026, 2, 2), H))
    seen, real = [], storage.connect

    def connect(*a, **kw):
        con = real(*a, **kw)
        seen.append(con.execute("SELECT current_setting('memory_limit'), current_setting('max_temp_directory_size')")
                    .fetchone())
        return con

    monkeypatch.setattr(storage, "connect", connect)
    render.render_list(cfg, catalog)
    render.render_describe(cfg, catalog["test_prices"])
    render.merged_descriptor(cfg, catalog["test_prices"])
    render.query_footer(cfg, catalog, ["test_prices"])
    assert len(seen) == 2 and set(seen) == {("476.8 MiB", "953.6 MiB")}


def test_a_table_without_files(table):
    cfg, _, t = table
    f = render.table_facts(cfg.data_dir, t)
    assert (f.rows, f.first, f.last, f.periods, f.window) == (0, None, None, [], None)
    assert f.duckdb_types["price"] == "DOUBLE"
