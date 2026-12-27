"""Compute on adele's ebas_aerosol the figures of Laj et al. 2020 (AMT 13, 4353), supplement Table S2, row
"JFJ TSI 3563": availability and median / 10th / 90th percentile of the hourly scattering at 550 nm in 2017,
per year and season (DJF read both ways: Jan-Feb + Dec 2017, and Dec 2016 to Feb 2017).

Their filter "sample relative humidity <= 50 %" can't be applied: adele does not store the RH of the sample.

Usage (from server/): uv run python ../qa/tools/published_check_ebas.py <data_dir>
"""
import sys

import duckdb

data = sys.argv[1]
con = duckdb.connect()
con.execute("SET TimeZone = 'UTC'")
con.execute(f"""CREATE VIEW s AS SELECT delivery_start AS t, scattering AS v FROM
    read_parquet('{data}/ebas_aerosol/scattering/*.parquet')
    WHERE instrument = 'TSI_3563_JFJ_dry' AND level = '2' AND wavelength = 550""")
periods = {
    "year 2017": ("2017-01-01", "2018-01-01", None),
    "DJF Jan-Feb+Dec 2017": ("2017-01-01", "2018-01-01", (12, 1, 2)),
    "DJF Dec 2016-Feb 2017": ("2016-12-01", "2017-03-01", None),
    "MAM 2017": ("2017-03-01", "2017-06-01", None),
    "JJA 2017": ("2017-06-01", "2017-09-01", None),
    "SON 2017": ("2017-09-01", "2017-12-01", None),
}
published = {"year 2017": (93, 0.91, 0.14, 8.73), "DJF Jan-Feb+Dec 2017": (91, 0.39, 0.09, 1.9),
             "DJF Dec 2016-Feb 2017": (91, 0.39, 0.09, 1.9), "MAM 2017": (82, 1.3, 0.21, 8.57),
             "JJA 2017": (100, 4.2, 0.44, 13.15), "SON 2017": (99, 0.54, 0.12, 3.5)}
for name, (a, b, months) in periods.items():
    cond = f"t >= TIMESTAMPTZ '{a} 00:00:00Z' AND t < TIMESTAMPTZ '{b} 00:00:00Z'"
    if months:
        cond += f" AND month(t) IN {months}"
        hours = con.execute(f"SELECT count(*) FROM range(TIMESTAMPTZ '{a} 00:00:00Z', TIMESTAMPTZ '{b} 00:00:00Z', "
                            f"INTERVAL 1 HOUR) r(t) WHERE month(t) IN {months}").fetchone()[0]
    else:
        hours = con.execute(f"SELECT epoch(TIMESTAMPTZ '{b} 00:00:00Z' - TIMESTAMPTZ '{a} 00:00:00Z') / 3600").fetchone()[0]
    n, med, p10, p90 = con.execute(f"SELECT count(v), median(v), quantile_cont(v, 0.1), quantile_cont(v, 0.9) "
                                   f"FROM s WHERE {cond}").fetchone()
    pa, pm, p1, p9 = published[name]
    print(f"{name:24s} availability {100 * n / hours:5.1f} % ({pa}) median {med:8.5f} ({pm}) "
          f"q10 {p10:8.5f} ({p1}) q90 {p90:8.5f} ({p9})   [{n} of {int(hours)} hours]")
