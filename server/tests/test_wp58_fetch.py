"""The fetch.py of WP5.8 on synthetic inputs (no network): meteoswiss_satellite (choice of file,
cells and blocks, missing values, an hour needs all three products), aeronet (the text answer),
solar_eclipses (the elements page, the local circumstances) and ebas_aerosol (file names, the
59-minute bins, wavelengths, flags, overlapping revisions). netCDF files are replaced by small
objects with the same interface (variables, dimensions, attributes)."""
from __future__ import annotations

import datetime as dt
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

DATASETS = Path(__file__).resolve().parents[2] / "datasets"
UTC = dt.timezone.utc


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_fetch", DATASETS / name / "fetch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Var:
    def __init__(self, data, dims=(), **attrs):
        self.data = np.asarray(data)
        self.dimensions = tuple(dims)
        for k, v in attrs.items():
            setattr(self, k, v)

    def __getitem__(self, key):
        return self.data[key]


class DS:
    def __init__(self, variables: dict, **attrs):
        self.variables = variables
        self.attrs = attrs

    def getncattr(self, k):
        return self.attrs[k]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ---------------------------------------------------------------- meteoswiss_satellite
@pytest.fixture
def sat():
    return load("meteoswiss_satellite")


def sat_file(sat, product: str, day: dt.date, value: float = 100.0, nan_cell=None, fill_cell=None) -> DS:
    a = np.full((24, sat.NLAT, sat.NLON), value, dtype="f4")
    if nan_cell:
        a[:, nan_cell[0], nan_cell[1]] = np.nan
    if fill_cell:
        a[:, fill_cell[0], fill_cell[1]] = 9.96921e36
    return DS({
        "lat": Var(sat.LAT0 + np.arange(sat.NLAT) * sat.STEP, ("lat",)),
        "lon": Var(sat.LON0 + np.arange(sat.NLON) * sat.STEP, ("lon",)),
        "time": Var(np.arange(24.0), ("time",), units=f"hours since {day:%Y-%m-%d} 00:00:00", calendar="standard"),
        sat.PRODUCTS[product]: Var(a, ("time", "lat", "lon")),
    })


def test_satellite_plan_takes_the_most_final_file(sat):
    names = {
        "ogd-satellite-derived-grid-archive.msg.sis.h_ch02.lonlat_20260901000000_20260930230000.nc": "A",
        "ogd-satellite-derived-grid.msg.sis.h_ch02.lonlat_20260920000000_20260920230000.nc": "D20",
        "ogd-satellite-derived-grid.msg.sis.h_ch02.lonlat_20261001000000_20261001230000.nc": "D1001",
        "ogd-surface-derived-grid-last.sreld_ch01r.swiss.lv95_20260901000000_20260930000000.nc": "L",
        "ogd-surface-derived-grid.sreld_ch01r.swiss.lv95_20260920000000_20260920000000.nc": "S20",
        "ogd-satellite-derived-grid.msg.sisdir.h_ch02.lonlat_20260920000000_20260920230000.nc": "other product",
    }
    days = [dt.date(2026, 9, 20), dt.date(2026, 10, 1), dt.date(2026, 10, 2)]
    p = sat.plan(names, days)
    assert p["sis"] == {"A": [dt.date(2026, 9, 20)], "D1001": [dt.date(2026, 10, 1)]}  # 10-02: no file
    assert p["srel"] == {"L": [dt.date(2026, 9, 20)]}
    assert p["cfc"] == {} and p["sisdif"] == {}


def test_satellite_blocks_and_cells(sat):
    blocks = sat.sat_blocks()
    assert len(blocks) == 9 * 20  # the last column (lon 10.75, one cell wide) is left out
    assert {n for *_, n in blocks} == {144, 84}  # 84: the northern row ends at 47.875
    assert blocks[0][:3] == ("45.75N_5.75E", 45.75, 5.75)
    st = pd.DataFrame({"station": ["IN", "EDGE", "OUT"], "lat": [46.0 + 0.004, 45.75, 48.5],
                       "lon": [7.0 - 0.004, 10.75, 7.0], "east": [0, 0, 0], "north": [0, 0, 0]})
    cells = sat.sat_cells(st)
    assert list(cells.station) == ["IN", "EDGE"]
    assert (cells.cell_lat.iloc[0], cells.cell_lon.iloc[0]) == (46.0, 7.0)
    assert (cells.k_lat.iloc[1], cells.k_lon.iloc[1]) == (0, sat.NLON - 1)


def daily_name(product: str, day: dt.date) -> str:
    return f"ogd-satellite-derived-grid.msg.{product}.h_ch02.lonlat_{day:%Y%m%d}000000_{day:%Y%m%d}230000.nc"


def test_satellite_read_nulls_missing_values_and_blocks(sat):
    day = dt.date(2026, 9, 20)
    st = pd.DataFrame({"station": ["A"], "lat": [45.75], "lon": [5.75], "east": [0], "north": [0]})
    cells, blocks = sat.sat_cells(st), sat.sat_blocks()
    ds = sat_file(sat, "sis", day, nan_cell=(0, 13), fill_cell=(0, 0))
    sat._open = lambda body, name: ds
    at, bl = sat.read_sat(b"", daily_name("sis", day), "sis", [day], cells, blocks)
    assert len(at) == 24 and at.sis.isna().all()  # the station's cell holds the fill value
    assert at.delivery_start.iloc[0] == pd.Timestamp("2026-09-20 00:00", tz="UTC")
    first = bl[bl.block == "45.75N_5.75E"]  # holds the filled cell
    second = bl[bl.block == "45.75N_6.00E"]  # holds the NaN cell (column 13)
    third = bl[bl.block == "45.75N_6.25E"]
    assert first.sis.isna().all() and second.sis.isna().all() and (third.sis == 100.0).all()


def run_fetch(sat, monkeypatch, files: dict, day: dt.date) -> dict:
    """fetch() for one day with the given files (name -> DS) as the only assets."""
    monkeypatch.setattr(sat, "_assets", lambda c: {n: n for n in files} if c == sat.SAT else {})
    monkeypatch.setattr(sat, "stations", lambda: pd.DataFrame(
        {"station": ["A"], "lat": [46.5], "lon": [7.5], "east": [2600000.0], "north": [1200000.0]}))

    class R:
        def __init__(self, url):
            self.content = url.encode()
    monkeypatch.setattr(sat, "_get", R)
    monkeypatch.setattr(sat, "_open", lambda body, name: files[name])
    start = dt.datetime.combine(day, dt.time(), UTC)
    return sat.fetch(start, start + dt.timedelta(days=1))


def test_satellite_an_hour_needs_all_three_products(sat, monkeypatch):
    day = dt.date(2026, 9, 20)
    files = {daily_name(p, day): sat_file(sat, p, day) for p in ("sis", "sisdif")}  # cfc missing
    out = run_fetch(sat, monkeypatch, files, day)
    assert out["satellite_at_stations"].empty and out["satellite_by_block"].empty
    assert list(out["satellite_at_stations"].columns) == ["station", "delivery_start", "sis", "sisdif", "cfc",
                                                          "cell_lat", "cell_lon"]
    cfc = sat_file(sat, "cfc", day, value=50.0)
    keep = np.arange(24) != 5  # the cfc file lacks the hour 05:00
    cfc.variables["time"].data = cfc.variables["time"].data[keep]
    cfc.variables["CFC"].data = cfc.variables["CFC"].data[keep]
    files[daily_name("cfc", day)] = cfc
    at = run_fetch(sat, monkeypatch, files, day)["satellite_at_stations"]
    assert len(at) == 24 and (at.sis == 100.0).all()  # sis kept at 05:00, cfc empty there
    assert at.cfc.isna().sum() == 1 and pd.isna(at.set_index("delivery_start").cfc[pd.Timestamp("2026-09-20 05:00", tz="UTC")])


def test_satellite_broken_archive_is_read_from_the_daily_file(sat, monkeypatch):
    """MeteoSwiss's sisdif archive of May 2026: 720 of its 744 time values missing, slices hour-major."""
    day = dt.date(2026, 9, 20)
    archive = "ogd-satellite-derived-grid-archive.msg.sis.h_ch02.lonlat_20260901000000_20260930230000.nc"
    broken = sat_file(sat, "sis", dt.date(2026, 9, 1), value=999.0)
    broken.variables["time"].data = np.ma.masked_array(np.arange(24.0), mask=[False] * 12 + [True] * 12)
    files = {archive: broken, **{daily_name(p, day): sat_file(sat, p, day) for p in ("sis", "sisdif", "cfc")}}
    out = run_fetch(sat, monkeypatch, files, day)
    at = out["satellite_at_stations"]
    assert len(at) == 24 and (at.sis == 100.0).all()  # from the daily file, not the broken archive
    del files[daily_name("sis", day)]
    assert run_fetch(sat, monkeypatch, files, day)["satellite_at_stations"].empty  # no other file: a hole


def test_satellite_times_must_be_the_steps_of_the_name(sat):
    day = dt.date(2026, 9, 20)
    ds = sat_file(sat, "sis", day)
    assert len(sat._times(ds, daily_name("sis", day))) == 24
    ds.variables["time"].data = np.arange(24.0)[::-1].copy()  # every hour, but in another order
    with pytest.raises(sat.BrokenFile, match="in order"):
        sat._times(ds, daily_name("sis", day))


def test_satellite_times_refuse_other_units(sat):
    ds = DS({"time": Var([0.0], ("time",), units="seconds since 1970-01-01")})
    with pytest.raises(RuntimeError, match="time units"):
        sat._times(ds, "x.nc")


# ---------------------------------------------------------------- aeronet
@pytest.fixture
def ae():
    return load("aeronet")


def aod_answer(rows: list[dict], extra_wavelength: bool = False) -> str:
    cols = ["AERONET_Site", "Date(dd:mm:yyyy)", "Time(hh:mm:ss)", "AOD_Empty", "AOD_Empty",
            *[f"AOD_{w}nm" for w in (1640, 1020, 870, 675, 500, 440, 380, 340, 551)],
            "Precipitable_Water(cm)", "440-870_Angstrom_Exponent", "380-500_Angstrom_Exponent",
            "440-675_Angstrom_Exponent", "500-870_Angstrom_Exponent", "340-440_Angstrom_Exponent",
            "Data_Quality_Level", "AERONET_Instrument_Number", "Solar_Zenith_Angle(Degrees)", "Optical_Air_Mass",
            "Last_Date_Processed"]
    lines = ["AERONET Data Download (Version 3 Direct Sun)", "AERONET Version 3", "Version 3: AOD Level 1.5",
             "The following data are cloud cleared ...", "Contact: PI=Someone", ",".join(cols)]
    for r in rows:
        vals = {c: "-999.000000" for c in cols}
        vals.update({"AERONET_Site": "Davos", "Date(dd:mm:yyyy)": r["date"], "Time(hh:mm:ss)": r["time"],
                     "AOD_500nm": r.get("aod_500", "0.100000"), "Data_Quality_Level": "lev15",
                     "AERONET_Instrument_Number": "943", "Last_Date_Processed": "04:11:2025"})
        if extra_wavelength:
            vals["AOD_551nm"] = "0.090000"
        lines.append(",".join(vals[c] for c in cols))
    return "\n".join(lines) + "\n"


def test_aeronet_parse(ae):
    df = ae.parse(aod_answer([{"date": "01:06:2025", "time": "16:38:27", "aod_500": "0.138257"},
                              {"date": "01:06:2025", "time": "16:44:12", "aod_500": "-999.000000"}]), "Davos", "AOD15")
    assert list(df.valid_at) == [pd.Timestamp("2025-06-01 16:38:27", tz="UTC"), pd.Timestamp("2025-06-01 16:44:12", tz="UTC")]
    assert df.aod_500.iloc[0] == pytest.approx(0.138257) and pd.isna(df.aod_500.iloc[1])
    assert pd.isna(df.aod_1640.iloc[0])  # -999 is null
    assert (df.level == "1.5").all() and df.instrument.iloc[0] == 943
    assert "Last_Date_Processed" not in df.columns and "last_date_processed" not in df.columns


def test_aeronet_refuses_unknown_wavelength_level_and_site(ae):
    with pytest.raises(RuntimeError, match="wavelengths not in the schema"):
        ae.parse(aod_answer([{"date": "01:06:2025", "time": "10:00:00"}], extra_wavelength=True), "Davos", "AOD15")
    with pytest.raises(RuntimeError, match="levels"):
        ae.parse(aod_answer([{"date": "01:06:2025", "time": "10:00:00"}]), "Davos", "AOD20")
    with pytest.raises(RuntimeError, match="another site"):
        ae.parse(aod_answer([{"date": "01:06:2025", "time": "10:00:00"}]), "Payerne", "AOD15")


def test_aeronet_empty_answer(ae):
    empty = "AERONET Data Download (Version 3 Direct Sun)\nAERONET Version 3\n"
    df = ae.parse(empty, "Davos", "SDA20")
    assert df.empty and "coarse_aod_500" in df.columns
    with pytest.raises(RuntimeError, match="not an AERONET answer"):
        ae.parse("<html>busy</html>", "Davos", "SDA20")


# ---------------------------------------------------------------- solar_eclipses
@pytest.fixture
def ecl():
    return load("solar_eclipses")


PAGE_2015 = """<html><title>Besselian Elements for Total Solar Eclipse of 2015 Mar 20</title><pre>
                          &Delta;T =    67.6 s         Saros Series =  120 (61/71)
            Polynomial Besselian Elements for:   2015 Mar 20   10:00:00.0 TDT  (=t0)

              n        x          y         d          l1         l2          &mu;

              0  -0.168295   0.939052   -0.21267   0.535950  -0.010156  328.10678
              1   0.5537398  0.1786475   0.016036  0.0000265  0.0000264  15.004414
              2   0.0000058 -0.0000541  -0.000000 -0.0000130 -0.0000129
              3  -0.0000094 -0.0000029

                             Tan &#402;1 = 0.0046950    Tan &#402;2 = 0.0046717
</pre></html>"""


def test_eclipse_elements_and_bern_2015(ecl):
    e = ecl.elements(PAGE_2015, "SE2015Mar20T")
    assert e["t0"] == 10.0 and e["dT"] == 67.6 and e["tf1"] == 0.0046950
    assert e["x"] == [-0.168295, 0.5537398, 0.0000058, -0.0000094] and e["mu"] == [328.10678, 15.004414]
    r = ecl.local_circumstances(e, 46.948, 7.447, 540.0)
    day = dt.date(2015, 3, 20)
    # Espenak, EclipseWise Table 2a: Bern begins 08:24, maximum 09:32, ends 10:44 UT, 0.751, 0.696
    assert ecl._instant(r["first"], day) == pd.Timestamp("2015-03-20 08:24:25", tz="UTC")
    assert ecl._instant(r["max"], day) == pd.Timestamp("2015-03-20 09:32:13", tz="UTC")
    assert ecl._instant(r["last"], day) == pd.Timestamp("2015-03-20 10:43:59", tz="UTC")
    assert round(r["magnitude"], 3) == 0.751 and round(r["obscuration"], 3) == 0.696
    assert ecl.local_circumstances(e, -40.0, 150.0, 0.0) is None  # night side and outside the shadow


def test_eclipse_catalogue_codes(ecl):
    page = ('<td><a href="../SEplot/SEplot2001/SE2026Aug12T.GIF" target=GLOBE>  2026 Aug 12 </a></td>'
            '<td><a href="../SEplot/SEplot2001/SE2027Feb06A.GIF" target=GLOBE>  2027 Feb 06 </a></td>')
    assert ecl.eclipses(page) == [("SE2026Aug12T", dt.date(2026, 8, 12), "total"),
                                  ("SE2027Feb06A", dt.date(2027, 2, 6), "annular")]
    with pytest.raises(RuntimeError, match="polynomial"):
        ecl.elements("<html>moved</html>", "SE2026Aug12T")


# ---------------------------------------------------------------- ebas_aerosol
@pytest.fixture
def ebas():
    return load("ebas_aerosol")


def test_ebas_select(ebas):
    names = [
        "CH0006C.20160101083000.20210323110018.sun_tracking_filter_radiometer..aerosol.4y.1h.CH04L_PMOD-WRC_PFR-N_DAV.CH04L_optical_transmission.lev2.nc",
        "CH0001G.20150225083000.20170103094808.sun_tracking_filter_radiometer..aerosol.25h.12h.CH04L_PMOD-WRC_PFR-N_JFJ.CH04L_optical_transmission.lev2.nc",
        "CH0001G.20100118073000.20110721000000.sun_tracking_filter_radiometer.sample_count.aerosol.10mo.1h.CH04L_PMOD-WRC_PFR-N_JFJ_dup.CH04L_optical_transmission..nc",
        "CH0001G.20260101000000.20261116151002.nephelometer...11mo.1h.CH02L_TSI_3563_JFJ_dry_NRT.CH02L_Neph_3563.lev1.5.nc",
        "CH0001G.20010101000000.20260528092427.nephelometer...12y.1h.CH02L_TSI_3563_JFJ_dry..lev2.nc",
        "CH0001G.20261019130000.20261116151201.nephelometer...4w.1h.CH02L_ne300_jfj_NRT.CH02L_ne300.lev1.5.nc",
        "CH0001G.20150101000000.20260602080153.filter_absorption_photometer.aerosol_absorption_coefficient.aerosol.11y.1h.CH02L_Magee_AE33_JFJ.CH02L_aethalometer_ae33.lev2.nc",
        "CH0001G.20260101010000.20261116151403.filter_absorption_photometer...10mo.1h.CH02L_Magee_AE33_JFJ_NRT.CH02L_eBC_v1.lev3b.nc",
    ]
    got = [(f["table"], f["instrument"], f["level"]) for f in ebas.select(names)]
    assert got == [("aod", "PMOD-WRC_PFR-N_DAV", "2"), ("scattering", "TSI_3563_JFJ_dry", "1.5"),
                   ("scattering", "ne300_jfj", "1.5"), ("absorption", "Magee_AE33_JFJ", "2")]


def pfr_file(start_minute: int, minutes: int, wavelengths=(367.6, 412.1, 500.4, 862.0)) -> DS:
    s = pd.Timestamp("2016-01-01 08:00", tz="UTC") + pd.Timedelta(minutes=start_minute)
    starts = [s + pd.Timedelta(hours=i) for i in range(3)]
    days = lambda t: (t - pd.Timestamp("1900-01-01", tz="UTC")).total_seconds() / 86400
    bnds = np.array([[days(t), days(t + pd.Timedelta(minutes=minutes))] for t in starts])
    aod = np.array([[0.05, np.nan, 0.07]] * len(wavelengths))
    qc = np.zeros((len(wavelengths), 2, 3), dtype="i4")
    qc[:, 0, 2] = 999
    return DS({
        "time": Var(bnds.mean(axis=1), ("time",), units="days since 1900-01-01 00:00:00 UTC"),
        "time_bnds": Var(bnds, ("time", "tbnds")),
        "Wavelength": Var(np.array(wavelengths), ("Wavelength",)),
        "aerosol_optical_depth_amean": Var(aod, ("Wavelength", "time")),
        "aerosol_optical_depth_amean_qc": Var(qc, ("Wavelength", "flags", "time")),
    }, timezone="UTC")


def test_ebas_pfr_bins_wavelengths_flags(ebas, monkeypatch):
    monkeypatch.setattr(ebas, "_open", lambda name: pfr_file(30, 59))
    f = {"table": "aod", "name": "x", "station": "CH0006C", "instrument": "PMOD-WRC_PFR-N_DAV", "level": "2",
         "revision": "20210323110018", "start": "20160101083000"}
    df = ebas.read(f, dt.datetime(2016, 1, 1, tzinfo=UTC), dt.datetime(2016, 1, 2, tzinfo=UTC))
    assert sorted(set(df.wavelength)) == [368, 412, 500, 862]
    assert set(df.resolution) == {"PT59M"} and df.delivery_start.min() == pd.Timestamp("2016-01-01 08:30", tz="UTC")
    assert len(df) == 8  # the NaN hour gives no row
    assert set(df["flags"]) == {"", "999"} and df.station.iloc[0] == "Davos"
    monkeypatch.setattr(ebas, "_open", lambda name: pfr_file(0, 60, wavelengths=(380.0,)))
    with pytest.raises(RuntimeError, match="not near"):
        ebas.read(f, dt.datetime(2016, 1, 1, tzinfo=UTC), dt.datetime(2016, 1, 2, tzinfo=UTC))


def neph_file(value: float, dust: bool) -> DS:
    t0 = (pd.Timestamp("2025-06-01", tz="UTC") - pd.Timestamp("1900-01-01", tz="UTC")).total_seconds() / 86400
    bnds = np.array([[t0 + i / 24, t0 + (i + 1) / 24] for i in range(2)])
    qc = np.zeros((3, 1, 2), dtype="i4")
    if dust:
        qc[:, 0, :] = 410
    return DS({
        "time": Var(bnds.mean(axis=1), ("time",), units="days since 1900-01-01 00:00:00 UTC"),
        "time_bnds": Var(bnds, ("time", "tbnds")),
        "Wavelength": Var(np.array([450.0, 550.0, 700.0]), ("Wavelength",)),
        "aerosol_light_scattering_coefficient_amean": Var(np.full((3, 2), value), ("Wavelength", "time")),
        "aerosol_light_scattering_coefficient_amean_qc": Var(qc, ("Wavelength", "flags", "time")),
    }, timezone="UTC")


def test_ebas_latest_revision_wins_and_dust_flag(ebas, monkeypatch):
    old = "CH0001G.20150101000000.20200101000000.nephelometer...11y.1h.CH02L_TSI_3563_JFJ_dry.CH02L_Neph_3563.lev2.nc"
    new = "CH0001G.20150101000000.20260528092427.nephelometer...11y.1h.CH02L_TSI_3563_JFJ_dry.CH02L_Neph_3563.lev2.nc"
    monkeypatch.setattr(ebas, "catalog", lambda: [old, new])
    monkeypatch.setattr(ebas, "_open", lambda name: neph_file(2.0, True) if name == new else neph_file(1.0, False))
    out = ebas.fetch(dt.datetime(2025, 6, 1, tzinfo=UTC), dt.datetime(2025, 6, 2, tzinfo=UTC))
    s = out["scattering"]
    assert len(s) == 6 and (s.scattering == 2.0).all() and s.sahara_dust_flag.all()
    assert set(s.level) == {"2"} and set(s["flags"]) == {"410"}
    assert out["aod"].empty and list(out["aod"].columns) == ebas.COLUMNS["aod"]
