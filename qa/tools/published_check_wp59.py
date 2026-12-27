"""Published figures of WP5.9, computed on the stored data with adele's engine; with --write, the
figures that match become the datasets' checks.yaml. Notes: qa/published_figures_wp59.md.

Usage, from server/:  uv run python ../qa/tools/published_check_wp59.py [--write]

Sources (collected 2026-11-16 by Claude):
- DWD's monthly Hess-Brezowsky PDFs: the count tables of the December PDF of each year give the
  days per circulation form for the whole year (column "Jahr"). Read with pdftotext from the
  swissgrid project's copies (identical to DWD's PDFs of 2026-11-16 where compared).
- wetterdienst.de, "Wetterlagenklassifikation - ein anderer Blick auf den bisherigen Sommer",
  2016-08-08 (Lars Kirchhübel, DWD Offenbach): days of June and July 2016 in the subjective
  classification.
- James and Ostermöller 2026, "GWL-REA: A highly optimized numerical method for classifying
  European Grosswetterlagen ...", EGUsphere preprint, doi:10.5194/egusphere-2026-3911, Table 1
  and section 2.
- The Grams regime data package V1.3 (Zenodo 21468336), headers of
  wr_data/WR_lifecycle_information_<regime>.txt ("clsfd EOF", "total mxI").
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

from adele_server import catalog as catalog_mod
from adele_server import config as config_mod
from adele_server import engine

ROOT = Path(__file__).resolve().parents[2]
SGP = Path("/Users/ren/switchdrive/backup/_EnTr/projects/swissgrid_project/data/weather_types/raw_nosync")

DWD_PDF = ("DWD, Großwetterlage Dezember {y} (PDF of the Vorhersage- und Beratungszentrale), count table, row "
           "'{row}', column 'Jahr', https://www.dwd.de/DE/leistungen/grosswetterlage/{y}/gwl_dezember.pdf")
WD2016 = ("wetterdienst.de, Thema des Tages, 'Wetterlagenklassifikation - ein anderer Blick auf den bisherigen "
          "Sommer', 2016-08-08 (Lars Kirchhübel, DWD Offenbach), https://www.wetterdienst.de/Deutschlandwetter/"
          "Thema_des_Tages/2290/wetterlagenklassifikation-ein-anderer-blick-auf-den-bisherigen-sommer")
JAMES = ("James and Ostermöller 2026, GWL-REA: A highly optimized numerical method for classifying European "
         "Grosswetterlagen based on circulation and air mass considerations, EGUsphere preprint, "
         "https://doi.org/10.5194/egusphere-2026-3911, {where}")
GRAMS = ("Grams, Year-round North Atlantic-European Weather Regimes in ERA5 reanalysis, V1.3, Zenodo "
         "https://doi.org/10.5281/zenodo.21468336, wr_data/WR_lifecycle_information_{r}.txt, header '{what}'")


def dwd_year_totals(year: int) -> dict[str, int]:
    """zonal, mixed, meridional, transition: the column 'Jahr' of the December PDF of the year."""
    text = subprocess.run(["pdftotext", "-layout", str(next(SGP.glob(f"gwl/gwl_{year}_12_*.pdf"))), "-"],
                          capture_output=True, check=True, text=True).stdout
    lines = text.splitlines()
    out = {}
    for key, label in (("zonal", "zonale Zirkulation"), ("mixed", "gemischte Zirkulation"),
                       ("meridional", "meridiane Zirkulation")):
        row = next(line for line in lines if line.strip().startswith(label))
        out[key] = int(row.split()[-1])
    # "Übergangs-" / "lage (Tage)" around a line of 17 numbers or dashes, in the table "Summe"
    k = next(i for i, line in enumerate(lines) if re.match(r"^\s*Übergangs", line) and "/" not in line)
    near = [line for line in lines[k - 3:k + 5] if len(re.findall(r"(?:^|\s)(?:\d+|-)(?=\s|$)", line)) >= 12]
    out["transition"] = int(near[0].split()[-1])
    return out


def figures() -> list[dict]:
    f = []
    # --- dwd_gwl_hess_brezowsky: DWD's yearly counts per circulation form
    labels = {"zonal": "zonale Zirkulation", "mixed": "gemischte Zirkulation",
              "meridional": "meridiane Zirkulation", "transition": "Übergangslage (Tage)"}
    for y in range(2010, 2026):
        tot = dwd_year_totals(y)
        for key, n in tot.items():
            f.append(dict(dataset="dwd_gwl_hess_brezowsky", name=f"days_{key}_{y}",
                          question=f"Days of {y} (calendar year, DWD's dates) with circulation form {key}",
                          sql=f"SELECT count(*) FROM dwd_gwl_hess_brezowsky.types\n"
                              f"WHERE circulation = '{key}' AND year(delivery_date) = {y}",
                          expected=n, tolerance=0.5, source=DWD_PDF.format(y=y, row=labels[key])))
    for name, q, cond, month, n in [
            ("cyclonic_days_2016_06", "cyclonic (cyclonality z)", "cyclonality = 'z'", 6, 27),
            ("cyclonic_days_2016_07", "cyclonic (cyclonality z)", "cyclonality = 'z'", 7, 21),
            ("meridional_days_2016_06", "meridional circulation", "circulation = 'meridional'", 6, 19),
            ("meridional_days_2016_07", "meridional circulation", "circulation = 'meridional'", 7, 13)]:
        f.append(dict(dataset="dwd_gwl_hess_brezowsky", name=name,
                      question=f"Days of {['June', 'July'][month - 6]} 2016 with a {q} Grosswetterlage",
                      sql=f"SELECT count(*) FROM dwd_gwl_hess_brezowsky.types\n"
                          f"WHERE {cond} AND delivery_date >= DATE '2016-{month:02d}-01'\n"
                          f"  AND delivery_date < DATE '2016-{month + 1:02d}-01'",
                      expected=n, tolerance=0.5, source=WD2016))
    # --- dwd_gwl_rea: Table 1 (frequency 1940-2025, %, one decimal)
    table1 = {"Wa": 4.5, "Wz": 9.5, "Ws": 2.0, "Ww": 3.3, "SWa": 5.7, "SWz": 4.3, "NWa": 3.5, "NWz": 5.7, "HM": 3.7,
              "BMa": 7.4, "BMz": 3.6, "TM": 1.6, "Na": 1.6, "Nz": 1.7, "HNa": 2.1, "HNz": 3.1, "HB": 2.8, "TrM": 4.1,
              "NEa": 2.2, "NEz": 1.9, "HFa": 2.8, "HFz": 2.7, "HNFa": 2.2, "HNFz": 1.9, "SEa": 4.2, "SEz": 1.5,
              "Sa": 3.9, "Sz": 1.5, "TB": 2.0, "TrW": 3.3}
    for gwl, pct in table1.items():
        f.append(dict(dataset="dwd_gwl_rea", name=f"freq_1940_2025_{gwl.lower()}",
                      question=f"Share of the days of 1940-2025 with GWL {gwl}, %",
                      sql=f"SELECT 100.0 * count(*) FILTER (WHERE gwl = '{gwl}') / count(*)\n"
                          f"FROM dwd_gwl_rea.types WHERE delivery_date BETWEEN DATE '1940-01-01' AND DATE '2025-12-31'",
                      expected=pct, tolerance=0.05, source=JAMES.format(where="Table 1, column Freq.")))
    for lo, hi, pct in ((1951, 1987, 3.2), (1988, 2024, 4.2)):
        f.append(dict(dataset="dwd_gwl_rea", name=f"freq_bmz_{lo}_{hi}",
                      question=f"Share of the days of {lo}-{hi} with GWL BMz, %",
                      sql=f"SELECT 100.0 * count(*) FILTER (WHERE gwl = 'BMz') / count(*)\nFROM dwd_gwl_rea.types "
                          f"WHERE delivery_date BETWEEN DATE '{lo}-01-01' AND DATE '{hi}-12-31'",
                      expected=pct, tolerance=0.05, source=JAMES.format(where="section 2, line 319")))
    for y, n in ((2024, 37), (2022, 27)):
        f.append(dict(dataset="dwd_gwl_rea", name=f"bmz_days_summer_{y}",
                      question=f"Days of BMz in the summer (June to August) of {y}",
                      sql=f"SELECT count(*) FROM dwd_gwl_rea.types WHERE gwl = 'BMz'\n"
                          f"  AND delivery_date BETWEEN DATE '{y}-06-01' AND DATE '{y}-08-31'",
                      expected=n, tolerance=0.5, source=JAMES.format(where="section 2, lines 320-321")))
    # --- grams_weather_regimes: the headers of the life-cycle files of V1.3
    eof = {"AT": 7958, "ZO": 9818, "ScTr": 8463, "AR": 8062, "EuBL": 8191, "ScBL": 8749, "GL": 8619}
    mxi = {"AT": 32251, "ZO": 29872, "ScTr": 35676, "AR": 30904, "EuBL": 32373, "ScBL": 32381, "GL": 30015}
    for r, n in eof.items():
        f.append(dict(dataset="grams_weather_regimes", name=f"eof_steps_{r.lower()}",
                      question=f"6-hourly steps of the EOF clustering (1979-01-11 to 2019-12-31) in the cluster {r}",
                      sql=f"SELECT count(*) FROM grams_weather_regimes.regimes\nWHERE regime_eof = '{r}'",
                      expected=n, tolerance=0.5, source=GRAMS.format(r=r, what=f"clsfd EOF : {n}/59860")))
    for r, n in mxi.items():
        f.append(dict(dataset="grams_weather_regimes", name=f"max_index_steps_{r.lower()}_v13",
                      question=f"3-hourly steps from 1950-01-11 00 to 2026-07-04 21 UTC whose largest index is {r}",
                      sql=f"SELECT count(*) FROM grams_weather_regimes.regimes\nWHERE regime_max_index = '{r}'\n"
                          f"  AND valid_at < TIMESTAMPTZ '2026-07-05 00:00:00+00'",
                      expected=n, tolerance=0.5, source=GRAMS.format(r=r, what=f"total mxI : {n}/223472")))
    return f


HEADERS = {
    "dwd_gwl_hess_brezowsky": """\
# Published figures that this dataset must reproduce (skills/add-dataset, step 8). Collected and
# checked 2026-11-16 by Claude with qa/tools/published_check_wp59.py, which writes this file; notes
# and the figures left out: qa/published_figures_wp59.md.
#
# DWD's own count tables: the column "Jahr" of the December PDF of each year 2010-2025 gives the
# days of the year per circulation form. They come from the same PDFs as the days, so they test
# the reading of the day lists and the mapping of each type to its form, not the classification.
# wetterdienst.de (2016) counted the days of June and July 2016 in the subjective classification.
# Counts of days: tolerance 0.5. Years and months are DWD's dates (delivery_date).
""",
    "dwd_gwl_rea": """\
# Published figures that this dataset must reproduce (skills/add-dataset, step 8). Collected and
# checked 2026-11-16 by Claude with qa/tools/published_check_wp59.py, which writes this file; notes
# and the figures left out: qa/published_figures_wp59.md.
#
# James and Ostermöller 2026 (EGUsphere preprint, doi:10.5194/egusphere-2026-3911), the authors of
# GWL-REA at DWD: Table 1 gives the frequency of each class over 1940-2025 in percent with one
# decimal (tolerance 0.05), section 2 the frequency of BMz in two periods and its days in two
# summers (tolerance 0.5 for days). Summer: June to August. 1940-2025 is a closed period: a new
# quarter does not change these figures, a revision of old days would.
""",
    "grams_weather_regimes": """\
# Published figures that this dataset must reproduce (skills/add-dataset, step 8). Collected and
# checked 2026-11-16 by Claude with qa/tools/published_check_wp59.py, which writes this file; notes
# and the figures left out: qa/published_figures_wp59.md.
#
# The authors' counts in the headers of wr_data/WR_lifecycle_information_<regime>.txt of V1.3:
# "clsfd EOF" (6-hourly steps of the clustering period per EOF cluster, of 59,860) and "total mxI"
# (3-hourly steps per regime of the largest index, of 223,472 = 1950-01-11 00 to 2026-07-04 21 UTC).
# The second count is bound to V1.3's period, so a later release leaves it as it is unless it
# changes old steps. Counts of steps: tolerance 0.5.
""",
}


def _block_strings(dumper: yaml.SafeDumper, s: str) -> yaml.ScalarNode:
    """SQL on several lines as a YAML block (|), as in the checks.yaml written by hand."""
    return dumper.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None)


yaml.add_representer(str, _block_strings, Dumper=yaml.SafeDumper)


def main() -> int:
    write = "--write" in sys.argv
    cfg = config_mod.load("adele-server.toml")
    cat = catalog_mod.load_catalog(cfg.datasets_dirs)
    by_ds: dict[str, list[dict]] = {}
    bad = 0
    for fig in figures():
        got = engine.run(cat, cfg.data_dir, cfg.query, fig["sql"]).rows[0][0]
        ok = got is not None and abs(float(got) - fig["expected"]) <= fig["tolerance"]
        bad += not ok
        print(f"{'ok  ' if ok else 'DIFF'} {fig['dataset']}.{fig['name']}: published {fig['expected']}, adele "
              f"{round(float(got), 3) if got is not None else None}")
        if ok:
            entry = {k: fig[k] for k in ("name", "question", "sql", "expected", "tolerance", "source")}
            entry["sql"] = fig["sql"] + "\n"
            by_ds.setdefault(fig["dataset"], []).append(entry)
    print(f"{sum(len(v) for v in by_ds.values())} match, {bad} differ")
    if write:
        for ds, checks in by_ds.items():
            body = yaml.safe_dump({"checks": checks}, sort_keys=False, allow_unicode=True, width=100)
            (ROOT / "datasets" / ds / "checks.yaml").write_text(HEADERS[ds] + body)
            print(f"wrote datasets/{ds}/checks.yaml ({len(checks)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
