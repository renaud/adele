# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "requests>=2.31", "duckdb>=1.1", "pyarrow>=15"]
# ///
"""Compare AERONET's own daily averages (print_web_data_v3, AVG=20) with the daily means of adele's points.

For each request below: download AERONET's daily averages (raw answer saved in <raw_dir>), compute the mean and
the number of points per UTC day from adele's stored points (aeronet.aod / aeronet.sda), and print both, per
day and column. AERONET's averages are computed by the source from the same points, so they are published
figures in the sense of skills/add-dataset step 8 (they test the parse, the UTC day and the level).

Usage: uv run --script qa/tools/published_check_aeronet.py <data_dir> <raw_dir>
"""
import io
import sys
from pathlib import Path

import duckdb
import pandas as pd
import requests

URL = "https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3"
REQUESTS = [  # (site, product, first day, last day)
    ("Davos", "AOD20", "2022-03-01", "2022-03-31"),
    ("Davos", "AOD15", "2022-03-13", "2022-03-16"),
    ("Davos", "SDA20", "2022-03-14", "2022-03-17"),
    ("Davos", "AOD20", "2021-02-04", "2021-02-09"),
    ("Davos", "AOD20", "2023-09-29", "2023-10-02"),
    ("Davos", "AOD20", "2024-04-06", "2024-04-09"),
    ("Davos", "AOD20", "2019-06-01", "2019-06-30"),
    ("Payerne", "AOD15", "2025-06-01", "2025-06-30"),
    ("Laegeren", "AOD15", "2023-07-01", "2023-07-11"),
]
COLS = {"AOD": {"AOD_500nm": "aod_500", "AOD_870nm": "aod_870", "440-870_Angstrom_Exponent": "ae_440_870"},
        "SDA": {"Total_AOD_500nm[tau_a]": "total_aod_500", "Coarse_Mode_AOD_500nm[tau_c]": "coarse_aod_500",
                "Fine_Mode_AOD_500nm[tau_f]": "fine_aod_500"}}


def daily(site, product, a, b, raw: Path) -> pd.DataFrame:
    y, m, d = a.split("-")
    y2, m2, d2 = b.split("-")
    p = {"site": site, "year": y, "month": int(m), "day": int(d), "year2": y2, "month2": int(m2), "day2": int(d2),
         product: 1, "AVG": 20, "if_no_html": 1}
    f = raw / f"{site}_{product}_{a}_{b}_daily.txt"
    if not f.exists():
        r = requests.get(URL, params=p, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    lines = f.read_text(encoding="latin-1").splitlines()
    head = next(i for i, ln in enumerate(lines) if ln.startswith("AERONET_Site,"))
    names, seen = [], {}
    for c in (c.strip() for c in lines[head].split(",")):
        seen[c] = seen.get(c, 0) + 1
        names.append(c if seen[c] == 1 else f"{c}#{seen[c]}")
    df = pd.read_csv(io.StringIO("\n".join(lines[head + 1:])), header=None, names=names, keep_default_na=False)
    date_col = next(c for c in names if "dd:mm:yyyy" in c)
    df["day"] = pd.to_datetime(df[date_col], format="%d:%m:%Y").dt.date
    return df[(df.day >= pd.Timestamp(a).date()) & (df.day <= pd.Timestamp(b).date())]


def main(data: str, raw: Path) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    pd.set_option("display.width", 250)
    for site, product, a, b in REQUESTS:
        kind, level = product[:3], {"15": "1.5", "20": "2.0"}[product[3:]]
        src = daily(site, product, a, b, raw)
        cols = COLS[kind]
        table = kind.lower()
        sel = ", ".join(f"avg({v}) AS {v}, count({v}) AS n_{v}" for v in cols.values())
        ours = con.execute(f"""
            SELECT CAST(valid_at AS DATE) AS day, {sel}
            FROM read_parquet('{data}/aeronet/{table}/*.parquet')
            WHERE site = ? AND level = ? AND valid_at >= TIMESTAMPTZ '{a} 00:00:00Z'
              AND valid_at < TIMESTAMPTZ '{b} 00:00:00Z' + INTERVAL 1 DAY
              AND superseded_at IS NULL
            GROUP BY 1 ORDER BY 1""", [site, level]).df() if "superseded_at" in _columns(con, data, table) else \
            con.execute(f"""
            SELECT CAST(valid_at AS DATE) AS day, {sel}
            FROM read_parquet('{data}/aeronet/{table}/*.parquet')
            WHERE site = ? AND level = ? AND valid_at >= TIMESTAMPTZ '{a} 00:00:00Z'
              AND valid_at < TIMESTAMPTZ '{b} 00:00:00Z' + INTERVAL 1 DAY
            GROUP BY 1 ORDER BY 1""", [site, level]).df()
        ours["day"] = pd.to_datetime(ours["day"]).dt.date
        print(f"== {site} {product} {a}..{b}: AERONET {len(src)} days, adele {len(ours)} days")
        m = src.merge(ours, on="day", how="outer", indicator=True)
        worst = {}
        for c, v in cols.items():
            n_src = pd.to_numeric(m.get(f"N[{c}]"), errors="coerce")
            val = pd.to_numeric(m[c], errors="coerce").where(lambda s: s != -999)
            m[f"src_{v}"], m[f"src_n_{v}"] = val, n_src
            worst[v] = ((m[f"src_{v}"] - m[v]).abs().max(), int(((m[f"src_n_{v}"] != m[f"n_{v}"]) &
                                                                  m[f"src_n_{v}"].notna()).sum()))
        show = ["day", "_merge"] + [x for v in cols.values() for x in (f"src_{v}", v, f"src_n_{v}", f"n_{v}")]
        print(m[show].to_string(index=False))
        print("   max abs diff and days whose N differs:", worst)


def _columns(con, data, table):
    return set(con.execute(f"SELECT * FROM read_parquet('{data}/aeronet/{table}/*.parquet') LIMIT 0").df().columns)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
