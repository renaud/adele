# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31"]
# ///
"""Fetch BFE's register of electricity production plants (Elektrizitätsproduktionsanlagen).

Source: opendata.swiss dataset `elektrizitatsproduktionsanlagen`, the STAC item
https://data.geo.admin.ch/api/stac/v0.9/collections/ch.bfe.elektrizitaetsproduktionsanlagen/items
and its asset `elektrizitaetsproduktionsanlagen_2056.csv.zip` (no key). Data model (INTERLIS):
https://models.geo.admin.ch/BFE/ElectricityProductionPlants_V1_1.ili, version 2026-01-18. Parser
after swissgrid_project (`code/datasets/fetch_bfe.py register`, 2026-11-01), which kept the PV
plants only; this file keeps every plant and the PV details.

Measured on 2026-11-16 (the zip of that day, WP5.6; scratch profile):

- The zip (19,195,387 bytes, Last-Modified 2026-09-16 21:49 UTC) is byte for byte the one that
  swissgrid_project downloaded on 2026-11-01: same sha256. The description says "updated monthly";
  the asset was not replaced between 2026-09-16 and 2026-11-16. Files inside, dated 2026-09-14:
  ElectricityProductionPlant.csv (339,499 rows), PlantDetail.csv (406,676 rows), and the
  catalogues MainCategory, SubCategory, PlantCategory and Orientation (id, de, fr, it, en).
- Plants: `xtf_id` unique (4 to 6 digits). 337,455 PV plants (8,829.2 MW), 1,325 hydro
  (12,875.8 MW), 434 biomass, 188 natural gas, 64 wind, 28 waste, 4 nuclear (3,014.6 MW), 1 crude
  oil. BeginningOfOperation 1863-01-01 .. 2026-07-30. No unit in the data model; the values are kW
  (the storage plant at Naters, Bitsch, 349,576: about 340 MW). TotalPower >= InitialPower in every
  row. Empty: Address 2,488, EGID 8,284, position 2,514, PlantCategory 10,529.
- PlantDetail: one row per part of a plant (`ElectricityProductionPlantR` = the plant's `xtf_id`),
  `xtf_id` unique (10 digits with leading zeros); every row is of a PV plant, and 230,664 of the
  337,455 PV plants have rows (1 to 10 and more). Parts exist for nearly every PV plant
  commissioned from 2021 on (22,712 of 23,329 in 2021) and for few before 2020 (959 of 14,548 in
  2019). The Date of EVERY part equals its plant's BeginningOfOperation: parts are not dated
  extensions. The parts sum to TotalPower in 221,325 of 230,664 plants; in 140 plants they sum to
  more than 100 times TotalPower (216,000 against 229.5 kW in Dietikon), 1,714 MW too many in
  all, most commissioned in 2020-2021: W written as kW, it seems, but the ratio is not exactly
  1000. Inclination 0 .. 90 (whole numbers, median 23), empty in 115 rows; Orientation empty in
  13,953 rows; zenith is never used.
- Position: LV95 (EPSG:2056) in m, `_x` east and `_y` north.

What this file does:

- Two tables: `plants` (every plant) and `plant_details` (the parts of the PV plants), each the
  whole register at every call (D22). The zip is the raw answer (adele.raw: keep, D33): each new
  state of the register is kept, because the source replaces it and drops the plants taken out of
  service.
- Catalogue ids --> readable codes (subcat_2 --> photovoltaic). Each id is checked against the
  English label of the catalogue in the zip: a renumbered catalogue stops the fetch.
- `suspect` = 'power_too_high' on every part of a plant whose parts sum to more than 100 times its
  TotalPower; the values are kept.
- lat and lon from LV95 by swisstopo's approximate formulas (about 1 m; checked against pyproj on
  swissgrid_project's copy, see WP5.6).
- Stops on a missing file, other columns, a duplicated id, a detail of an unknown plant, an
  unknown catalogue id, or an answer that is not 200.
"""
from __future__ import annotations

import io
import zipfile

import pandas as pd
import requests

STAC_ITEMS = "https://data.geo.admin.ch/api/stac/v0.9/collections/ch.bfe.elektrizitaetsproduktionsanlagen/items"
ASSET = "elektrizitaetsproduktionsanlagen_2056.csv.zip"
TIMEOUT = 300
SUSPECT_RATIO = 100  # parts that sum to more than 100 x the plant's TotalPower: 140 plants (2026-09-16)

PLANT_COLUMNS = ["xtf_id", "Address", "PostCode", "Municipality", "Canton", "EGID", "BeginningOfOperation",
                 "InitialPower", "TotalPower", "MainCategory", "SubCategory", "PlantCategory", "_x", "_y"]
DETAIL_COLUMNS = ["xtf_id", "Date", "Power", "Inclination", "Orientation", "PlantCategory",
                  "ElectricityProductionPlantR"]
# catalogue id --> (code, English label in the zip)
MAIN = {"maincat_1": ("hydro", "Hydroelectric power"), "maincat_2": ("other_renewable", "Other renewable energies"),
        "maincat_3": ("nuclear", "Nuclear energy"), "maincat_4": ("fossil", "Fossil fuel")}
SUB = {"subcat_1": ("hydro", "Hydroelectric power"), "subcat_2": ("photovoltaic", "Photovoltaic"),
       "subcat_3": ("wind", "Wind energy"), "subcat_4": ("biomass", "Biomass"),
       "subcat_5": ("geothermal", "Geothermal energy"), "subcat_6": ("nuclear", "Nuclear energy"),
       "subcat_7": ("crude_oil", "Crude oil"), "subcat_8": ("natural_gas", "Natural gas"),
       "subcat_9": ("coal", "Coal"), "subcat_10": ("waste", "Waste")}
PLANT = {"plantcat_1": ("wastewater_hydro", "Wastewater power plant"),
         "plantcat_2": ("diversion", "Diversion power plant"), "plantcat_3": ("residual_flow", "Weir plant"),
         "plantcat_4": ("run_of_river", "Continuous power plant"),
         "plantcat_5": ("drinking_water", "Drinking water power plant"),
         "plantcat_6": ("pumped_storage", "Pumped storage power plant"), "plantcat_7": ("storage", "Storage power plant"),
         "plantcat_8": ("attached", "Attached"), "plantcat_9": ("integrated", "Integrated"),
         "plantcat_10": ("freestanding", "Freestanding"), "plantcat_11": ("biomass", "Biomass usage"),
         "plantcat_12": ("waste_incineration", "Waste incineration"),
         "plantcat_13": ("wastewater_treatment", "Wastewater treatment")}
ORIENT = {"orient_1": ("north", "North"), "orient_2": ("northeast", "Northeast"), "orient_3": ("east", "East"),
          "orient_4": ("southeast", "Southeast"), "orient_5": ("south", "South"),
          "orient_6": ("southwest", "Southwest"), "orient_7": ("west", "West"),
          "orient_8": ("northwest", "Northwest"), "orient_9": ("zenith", "Zenith")}
CATALOGUES = {"MainCategoryCatalogue.csv": MAIN, "SubCategoryCatalogue.csv": SUB,
              "PlantCategoryCatalogue.csv": PLANT, "OrientationCatalogue.csv": ORIENT}


def asset_url() -> str:
    r = requests.get(STAC_ITEMS, timeout=60)
    r.raise_for_status()
    urls = [a["href"] for it in r.json()["features"] for k, a in it["assets"].items() if k == ASSET]
    if len(urls) != 1:
        raise RuntimeError(f"{len(urls)} assets named {ASSET} in {STAC_ITEMS}")
    return urls[0]


def download(start, end):
    """The zip holds the whole register: the window can't choose anything."""
    url = asset_url()
    r = requests.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    yield {"name": ASSET, "url": url, "body": r.content}


def _csv(z: zipfile.ZipFile, name: str, columns: list[str] | None = None) -> pd.DataFrame:
    if name not in z.namelist():
        raise RuntimeError(f"{ASSET}: no {name} (files: {z.namelist()})")
    df = pd.read_csv(io.BytesIO(z.read(name)), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if columns is not None and list(df.columns) != columns:
        raise RuntimeError(f"{name}: columns {list(df.columns)}, expected {columns}")
    return df.replace("", None)


def _codes(s: pd.Series, mapping: dict, what: str) -> pd.Series:
    unknown = set(s.dropna()) - set(mapping)
    if unknown:
        raise RuntimeError(f"{what}: unknown catalogue ids {sorted(unknown)}")
    return s.map(lambda v: None if pd.isna(v) else mapping[v][0]).astype("string")


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="raise").astype("float64")


def lv95_to_wgs84(e: pd.Series, n: pd.Series) -> tuple[pd.Series, pd.Series]:
    """swisstopo's approximate formulas (LV95 --> WGS84), about 1 m."""
    y, x = (e - 2_600_000) / 1e6, (n - 1_200_000) / 1e6
    lam = 2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x**2 - 0.0436 * y**3
    phi = 16.9023892 + 3.238272 * x - 0.270978 * y**2 - 0.002528 * x**2 - 0.0447 * y**2 * x - 0.0140 * x**3
    return phi * 100 / 36, lam * 100 / 36


def parse(answers: list[dict]) -> dict[str, pd.DataFrame]:
    """The tables of the last answer (each answer is a whole register)."""
    if not answers:
        raise RuntimeError("no answer")
    a = answers[-1]
    if a["name"] != ASSET:
        raise RuntimeError(f"unexpected answer {a['name']!r}")
    z = zipfile.ZipFile(io.BytesIO(a["body"]))
    for name, mapping in CATALOGUES.items():
        cat = _csv(z, name)
        labels = {r["Catalogue_id"]: (r["en"] or "").strip() for _, r in cat.iterrows()}
        for cid, (_, label) in mapping.items():
            if cid in labels and labels[cid] != label:
                raise RuntimeError(f"{name}: {cid} is {labels[cid]!r}, expected {label!r}")
        new = set(labels) - set(mapping)
        if new:
            raise RuntimeError(f"{name}: new catalogue ids {sorted(new)}: add them to fetch.py and the descriptor")

    p = _csv(z, "ElectricityProductionPlant.csv", PLANT_COLUMNS)
    lat, lon = lv95_to_wgs84(_num(p["_x"]), _num(p["_y"]))
    plants = pd.DataFrame({
        "plant_id": p["xtf_id"].astype("string"),
        "main_category": _codes(p["MainCategory"], MAIN, "MainCategory"),
        "sub_category": _codes(p["SubCategory"], SUB, "SubCategory"),
        "plant_category": _codes(p["PlantCategory"], PLANT, "PlantCategory"),
        "beginning_of_operation": pd.to_datetime(p["BeginningOfOperation"], format="%Y-%m-%d").dt.date,
        "initial_power_kw": _num(p["InitialPower"]),
        "total_power_kw": _num(p["TotalPower"]),
        "address": p["Address"].astype("string"),
        "post_code": p["PostCode"].astype("string"),
        "municipality": p["Municipality"].astype("string"),
        "canton": p["Canton"].astype("string"),
        "egid": pd.to_numeric(p["EGID"], errors="raise").astype("Int64"),
        "e_lv95": _num(p["_x"]),
        "n_lv95": _num(p["_y"]),
        "lat": lat.round(6),
        "lon": lon.round(6),
    })
    if plants["plant_id"].duplicated().any():
        raise RuntimeError(f"ElectricityProductionPlant.csv: {int(plants['plant_id'].duplicated().sum())} duplicated xtf_id")

    d = _csv(z, "PlantDetail.csv", DETAIL_COLUMNS)
    details = pd.DataFrame({
        "detail_id": d["xtf_id"].astype("string"),
        "plant_id": d["ElectricityProductionPlantR"].astype("string"),
        "beginning_of_operation": pd.to_datetime(d["Date"], format="%Y-%m-%d").dt.date,
        "power_kw": _num(d["Power"]),
        "inclination_deg": _num(d["Inclination"]),
        "orientation": _codes(d["Orientation"], ORIENT, "PlantDetail.Orientation"),
        "plant_category": _codes(d["PlantCategory"], PLANT, "PlantDetail.PlantCategory"),
    })
    if details["detail_id"].duplicated().any():
        raise RuntimeError(f"PlantDetail.csv: {int(details['detail_id'].duplicated().sum())} duplicated xtf_id")
    orphan = ~details["plant_id"].isin(plants["plant_id"])
    if orphan.any():
        raise RuntimeError(f"PlantDetail.csv: {int(orphan.sum())} rows of no plant, e.g. {details.loc[orphan, 'plant_id'].head(3).tolist()}")
    parts = details.groupby("plant_id")["power_kw"].transform("sum")
    total = details["plant_id"].map(plants.set_index("plant_id")["total_power_kw"])
    details["suspect"] = pd.Series(pd.NA, index=details.index, dtype="string")
    details.loc[parts > SUSPECT_RATIO * total, "suspect"] = "power_too_high"
    return {"plants": plants, "plant_details": details}
