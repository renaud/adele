"""datasets/bfe_pv_estimate, bfe_pv_forecast and bfe_production_plants: fetch.py on synthetic answers
in the formats of the energy dashboard API and of the register's zip. No network: `_get`, `_probe`
and the download are replaced."""
from __future__ import annotations

import datetime as dt
import importlib.util
import io
import random
import zipfile
from pathlib import Path

import pandas as pd
import pytest

DATASETS = Path(__file__).resolve().parents[2] / "datasets"
UTC = dt.timezone.utc
H = dt.timedelta(hours=1)


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_fetch", DATASETS / name / "fetch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def t(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC)


def iso(x: dt.datetime) -> str:
    return x.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class FakeApi:
    """The /data endpoint: rows with from <= datetime_utc <= to, in no order, at most `limit`."""

    def __init__(self, rows: list[dict]):
        self.rows, self.calls = rows, []

    def __call__(self, params: dict) -> list[dict]:
        self.calls.append(params)
        lo, hi = pd.Timestamp(params["from"]), pd.Timestamp(params["to"])
        out = [r for r in self.rows if lo <= pd.Timestamp(r["datetime_utc"]) <= hi]
        if "filters" in params:
            col, _, val = params["filters"].partition("===")
            out = [r for r in out if r[col] == val]
        random.Random(len(self.calls)).shuffle(out)
        return out[: params["limit"]]


DISTRICTS = ["Aarau", "Küssnacht (SZ)", "Meilen"]


# --- bfe_pv_estimate ---------------------------------------------------------------------------

def estimate_rows(lo: dt.datetime, hours: int, districts=DISTRICTS) -> list[dict]:
    return [{"datetime_utc": iso(lo + i * H), "bezirk": b, "pv_produktion_schaetzung_kwh": 1000 * i + j,
             "pv_produktion_pronovo_schaetzung_kwh": 500 * i, "pv_produktion_schaetzung_fehler_lower_kwh": 900 * i,
             "pv_produktion_schaetzung_fehler_upper_kwh": 1100 * i}
            for i in range(hours) for j, b in enumerate(districts)]


def test_estimate_keeps_the_window_converts_kwh_and_needs_no_offset(monkeypatch):
    est = load("bfe_pv_estimate")
    api = FakeApi(estimate_rows(t("2026-11-10 00:00"), 48))
    monkeypatch.setattr(est, "_get", api)
    df = est.fetch(t("2026-11-10 05:00"), t("2026-11-11 05:00"))
    assert len(df) == 24 * 3
    assert df["delivery_start"].min() == pd.Timestamp("2026-11-10 05:00", tz="UTC")
    assert df["delivery_start"].max() == pd.Timestamp("2026-11-11 04:00", tz="UTC")
    row = df[(df["district"] == "Meilen") & (df["delivery_start"] == pd.Timestamp("2026-11-10 07:00", tz="UTC"))]
    assert row[["production_mwh", "pronovo_production_mwh", "lower_mwh", "upper_mwh"]].values.tolist() == [[7.002, 3.5, 6.3, 7.7]]
    assert all("offset" not in c or c["offset"] == 0 for c in api.calls)
    assert all(pd.Timestamp(c["to"]) - pd.Timestamp(c["from"]) < est.CHUNK for c in api.calls)


def test_estimate_splits_an_answer_that_reaches_the_limit(monkeypatch):
    est = load("bfe_pv_estimate")
    many = [f"D{i:03d}" for i in range(200)]  # 200 x 6 hours = 1200 rows > 1000
    api = FakeApi(estimate_rows(t("2026-11-10 00:00"), 6, many))
    monkeypatch.setattr(est, "_get", api)
    df = est.fetch(t("2026-11-10 00:00"), t("2026-11-10 06:00"))
    assert len(df) == 1200 and len(api.calls) == 3


def test_estimate_stops_on_a_new_column_and_on_a_duplicate(monkeypatch):
    est = load("bfe_pv_estimate")
    rows = estimate_rows(t("2026-11-10 00:00"), 2)
    rows[0]["neu_kwh"] = 1
    monkeypatch.setattr(est, "_get", FakeApi(rows))
    with pytest.raises(RuntimeError, match="columns changed"):
        est.fetch(t("2026-11-10 00:00"), t("2026-11-10 02:00"))
    rows = estimate_rows(t("2026-11-10 00:00"), 2)
    monkeypatch.setattr(est, "_get", FakeApi(rows + rows[:1]))
    with pytest.raises(RuntimeError, match="share an hour and a district"):
        est.fetch(t("2026-11-10 00:00"), t("2026-11-10 02:00"))


# --- bfe_pv_forecast ---------------------------------------------------------------------------

def run_rows(issued: dt.datetime, first_target: dt.datetime, hours: int, v1: bool = False,
             districts=DISTRICTS, kwh=lambda i, j: 100 * i + j) -> list[dict]:
    """A run as the API serves it: API stamp = end of the hour."""
    fc = load("bfe_pv_forecast")
    out = []
    for i in range(hours):
        for j, b in enumerate(districts):
            r = {"datetime_utc": iso(first_target + (i + 1) * H), "bezirk": b, "referenz_datetime_utc": iso(issued),
                 "pv_produktion_schaetzung_prognose_kwh": kwh(i, j), "pv_produktion_pronovo_schaetzung_prognose_kwh": 50 * i}
            r.update({k: (90 * i if v1 else None) for k in fc.BAND})
            r.update({k: (None if v1 else 80 * i) for k in fc.QUANTILES})
            out.append(r)
    return out


def api_table(*runs: list[dict]) -> list[dict]:
    """What the API keeps: per (target, district), the row of the last run."""
    keep = {}
    for run in runs:
        for r in run:
            keep[(r["datetime_utc"], r["bezirk"])] = r
    return list(keep.values())


@pytest.fixture
def fc(monkeypatch):
    mod = load("bfe_pv_forecast")
    run1 = run_rows(t("2026-11-15 14:00"), t("2026-11-14 23:00"), 120)
    run2 = run_rows(t("2026-11-16 14:00"), t("2026-11-15 23:00"), 120)
    api = FakeApi(api_table(run1, run2))
    monkeypatch.setattr(mod, "_get", api)
    monkeypatch.setattr(mod, "_probe", lambda now: [r for r in api.rows if r["referenz_datetime_utc"] == iso(t("2026-11-16 14:00"))][:3])
    return mod, api


def test_forecast_keeps_the_runs_of_the_window_and_moves_the_stamp_back(fc):
    mod, api = fc
    df = mod.fetch(t("2026-11-15 00:00"), t("2026-11-16 18:00"))
    runs = df.groupby("issued_at")["delivery_start"].agg(["count", "min", "max"])
    assert runs["count"].tolist() == [24 * 3, 120 * 3]  # run1 keeps the 24 hours that run2 doesn't cover
    assert runs["min"].tolist() == [pd.Timestamp("2026-11-14 23:00", tz="UTC"), pd.Timestamp("2026-11-15 23:00", tz="UTC")]
    assert set(df["model_version"]) == {"v2"} and df["suspect"].isna().all() and df["lower_mwh"].isna().all()
    row = df[(df["district"] == "Meilen") & (df["delivery_start"] == pd.Timestamp("2026-11-16 01:00", tz="UTC"))]
    assert row["production_mwh"].tolist() == [0.202]  # run2, i = 2, j = 2


def test_forecast_returns_nothing_without_a_new_run_and_reads_back_16_days(fc):
    mod, api = fc
    assert len(mod.fetch(t("2026-11-16 14:00:01"), t("2026-11-16 18:00"))) == 0
    assert api.calls == []  # only the probe
    mod.fetch(t("2026-11-16 00:00"), t("2026-11-16 18:00"))
    first = min(pd.Timestamp(c["from"]) for c in api.calls)
    last = max(pd.Timestamp(c["to"]) for c in api.calls)
    assert first == pd.Timestamp("2026-10-31 01:00", tz="UTC")  # start - 16 days, as an API stamp (+1 h)
    assert last >= pd.Timestamp("2026-11-22 14:00", tz="UTC")


def test_forecast_a_gap_before_the_newest_run_costs_one_answer_when_it_holds_no_run(fc):
    mod, api = fc
    assert len(mod.fetch(t("2026-11-15 14:00:01"), t("2026-11-16 14:00"))) == 0  # between run1 and run2
    assert len(api.calls) == 1 and api.calls[0]["filters"] == "bezirk===Aarau"
    assert pd.Timestamp(api.calls[0]["from"]) == pd.Timestamp("2026-11-13 15:00", tz="UTC")  # start - 2 days, API stamp


def test_forecast_a_gap_before_the_newest_run_that_holds_a_run_is_read_whole(fc):
    mod, api = fc
    df = mod.fetch(t("2026-11-15 00:00"), t("2026-11-16 00:00"))  # holds run1 only
    assert set(df["issued_at"]) == {pd.Timestamp("2026-11-15 14:00", tz="UTC")} and len(df) == 24 * 3
    assert len(api.calls) > 50  # the detection, then 16 + 1 + 6 days of 6-hour windows


def test_forecast_fails_when_a_new_run_came_out_during_the_fetch(fc, monkeypatch):
    mod, api = fc
    probes = iter([[{"referenz_datetime_utc": iso(t("2026-11-16 14:00")), "bezirk": b} for b in DISTRICTS],
                   [{"referenz_datetime_utc": iso(t("2026-11-17 14:00")), "bezirk": b} for b in DISTRICTS]])
    monkeypatch.setattr(mod, "_probe", lambda now: next(probes))
    with pytest.raises(RuntimeError, match="came out during the fetch"):
        mod.fetch(t("2026-11-16 00:00"), t("2026-11-16 18:00"))


def test_forecast_fails_on_a_run_published_in_part(fc):
    mod, api = fc
    gone = {(iso(t("2026-11-20 10:00")), "Aarau")}
    api.rows = [r for r in api.rows if (r["datetime_utc"], r["bezirk"]) not in gone]
    with pytest.raises(RuntimeError, match="same target hours"):
        mod.fetch(t("2026-11-16 00:00"), t("2026-11-16 18:00"))


def test_forecast_model_versions_and_spikes():
    mod = load("bfe_pv_forecast")
    rows = run_rows(t("2025-11-06 07:38"), t("2025-11-05 23:00"), 3, v1=True, kwh=lambda i, j: 150_000 if i == 1 else 10)
    rows += run_rows(t("2026-08-01 14:00"), t("2026-07-31 23:00"), 2, kwh=lambda i, j: 150_000)
    df = mod.frame(rows)
    v1 = df[df["model_version"] == "v1"]
    assert v1["lower_mwh"].notna().all() and v1["total_p95_mwh"].isna().all()
    assert v1["suspect"].fillna("").tolist().count("spike") == 3  # i == 1, three districts
    v2 = df[df["model_version"] == "v2"]
    assert v2["suspect"].isna().all() and v2["total_p95_mwh"].notna().all()
    both = run_rows(t("2026-08-01 14:00"), t("2026-07-31 23:00"), 1)
    both[0]["pv_produktion_schaetzung_fehler_lower_kwh"] = 1
    with pytest.raises(RuntimeError, match="neither or both"):
        mod.frame(both)


# --- bfe_production_plants ---------------------------------------------------------------------

CATALOGUES = {
    "MainCategoryCatalogue.csv": [("maincat_1", "Hydroelectric power"), ("maincat_2", "Other renewable energies")],
    "SubCategoryCatalogue.csv": [("subcat_1", "Hydroelectric power"), ("subcat_2", "Photovoltaic")],
    "PlantCategoryCatalogue.csv": [("plantcat_7", "Storage power plant"), ("plantcat_8", "Attached")],
    "OrientationCatalogue.csv": [("orient_5", "South"), ("orient_6", "Southwest")],
}


def register_zip(plants: list[str] | None = None, details: list[str] | None = None, cat=CATALOGUES) -> bytes:
    plants = plants if plants is not None else [
        "5686,Binenweg 5,3904,Naters,VS,892091,1969-09-01,349576,349576,maincat_1,subcat_1,plantcat_7,2642480.025,1130235.125",
        "100352,,3000,Bern,BE,,2020-05-01,8.5,10.25,maincat_2,subcat_2,,2600000,1200000",
    ]
    details = details if details is not None else [
        "0000000001,2020-05-01,8.5,30,orient_5,plantcat_8,100352",
        "0000000002,2022-06-01,1.75,,,plantcat_8,100352",
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        head = "﻿xtf_id,Address,PostCode,Municipality,Canton,EGID,BeginningOfOperation,InitialPower,TotalPower,MainCategory,SubCategory,PlantCategory,_x,_y"
        z.writestr("ElectricityProductionPlant.csv", "\n".join([head, *plants]) + "\n")
        z.writestr("PlantDetail.csv", "\n".join(["﻿xtf_id,Date,Power,Inclination,Orientation,PlantCategory,ElectricityProductionPlantR", *details]) + "\n")
        for name, rows in cat.items():
            z.writestr(name, "\n".join(["﻿Catalogue_id,de,fr,it,en", *(f"{i},x,x,x,{en} " for i, en in rows)]) + "\n")
    return buf.getvalue()


def test_register_parse_codes_nulls_and_position():
    mod = load("bfe_production_plants")
    tables = mod.parse([{"name": mod.ASSET, "url": "x", "body": register_zip()}])
    p = tables["plants"].set_index("plant_id")
    assert p.loc["5686", ["main_category", "sub_category", "plant_category"]].tolist() == ["hydro", "hydro", "storage"]
    assert p.loc["5686", "total_power_kw"] == 349576.0 and p.loc["5686", "egid"] == 892091
    bern = p.loc["100352"]
    assert pd.isna(bern["address"]) and pd.isna(bern["egid"]) and pd.isna(bern["plant_category"])
    assert bern["beginning_of_operation"] == dt.date(2020, 5, 1)
    assert (round(bern["lat"], 5), round(bern["lon"], 5)) == (46.95108, 7.43864)  # the origin of LV95, in Bern
    d = tables["plant_details"].set_index("detail_id")
    assert d.loc["0000000001", ["orientation", "plant_category", "inclination_deg"]].tolist() == ["south", "attached", 30.0]
    assert pd.isna(d.loc["0000000002", "orientation"]) and pd.isna(d.loc["0000000002", "inclination_deg"])


def test_register_stops_on_a_renumbered_catalogue_an_unknown_id_and_an_orphan():
    mod = load("bfe_production_plants")
    swapped = {**CATALOGUES, "SubCategoryCatalogue.csv": [("subcat_1", "Photovoltaic"), ("subcat_2", "Hydroelectric power")]}
    with pytest.raises(RuntimeError, match="subcat_1 is 'Photovoltaic'"):
        mod.parse([{"name": mod.ASSET, "url": "x", "body": register_zip(cat=swapped)}])
    added = {**CATALOGUES, "OrientationCatalogue.csv": CATALOGUES["OrientationCatalogue.csv"] + [("orient_10", "Up")]}
    with pytest.raises(RuntimeError, match="new catalogue ids"):
        mod.parse([{"name": mod.ASSET, "url": "x", "body": register_zip(cat=added)}])
    orphan = ["0000000003,2020-05-01,1,30,orient_5,plantcat_8,999"]
    with pytest.raises(RuntimeError, match="rows of no plant"):
        mod.parse([{"name": mod.ASSET, "url": "x", "body": register_zip(details=orphan)}])


def test_register_marks_the_parts_of_a_plant_that_sum_to_more_than_100_times_its_power():
    mod = load("bfe_production_plants")
    ok = mod.parse([{"name": mod.ASSET, "url": "x", "body": register_zip()}])["plant_details"]
    assert ok["suspect"].isna().all()  # 8.5 + 1.75 = the plant's 10.25 kW
    big = ["0000000001,2020-05-01,8500,30,orient_5,plantcat_8,100352",
           "0000000002,2020-05-01,1750,,,plantcat_8,100352"]
    d = mod.parse([{"name": mod.ASSET, "url": "x", "body": register_zip(details=big)}])["plant_details"]
    assert d["suspect"].tolist() == ["power_too_high", "power_too_high"]
    assert d["power_kw"].tolist() == [8500.0, 1750.0]  # kept as served
