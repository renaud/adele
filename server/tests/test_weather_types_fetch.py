"""The four fetch.py of WP5.9 on synthetic answers in their sources' formats: DWD's WLK text file,
GWL-REA's CSV, the Grams regime files, and the text that pypdf gives for DWD's Hess-Brezowsky
PDFs. No network: the downloads are replaced."""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import io
import zipfile
from pathlib import Path

import pandas as pd
import pytest

DATASETS = Path(__file__).resolve().parents[2] / "datasets"
UTC = dt.timezone.utc


def load(dataset: str):
    spec = importlib.util.spec_from_file_location(f"{dataset}_fetch", DATASETS / dataset / "fetch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- WLK

NONE = "-- -----"


def wlk_line(day: str, pairs: list[str]) -> str:
    return f" {day}   " + "   ".join(pairs + [NONE] * (11 - len(pairs))) + " "


@pytest.fixture
def wlk():
    return load("dwd_objective_weather_types")


def test_wlk_analysis_is_lead_0_and_forecasts_follow_the_12_utc_run(wlk):
    text = "\n".join(["<pre>\\n", wlk_line("19790701", ["15 NWAZT"]),
                      wlk_line("20261115", ["29 SWZAF", "39 SWZZF", "39 SWZZF", "20 NWAZF", "39 SWZZF", "39 SWZZF",
                                            "40 NWZZF", "39 SWZZF", "40 NWZZF", " 5 NWAAT", "26 XXZAF"]),
                      "\\n</pre>", "Datenformat:", "Jede Zeile enthaelt die Datum/-Zeit-Gruppe ..."])
    df = wlk.parse(text)
    assert len(df) == 12
    a = df[df["init_time"] == pd.Timestamp("2026-11-15 12:00", tz="UTC")]
    assert a["lead_h"].tolist() == [0, 12, 24, 36, 48, 60, 72, 96, 120, 144, 168]
    first = a.iloc[0]
    assert (first["valid_at"], first["wlk_num"], first["wlk"]) == (pd.Timestamp("2026-11-15 12:00", tz="UTC"), 29, "SWZAF")
    assert (first["advection"], first["cyclonality_950hpa"], first["cyclonality_500hpa"], first["humidity"]) == \
        ("SW", "Z", "A", "F")
    assert a.iloc[1]["valid_at"] == pd.Timestamp("2026-11-16 00:00", tz="UTC")  # lead 12: 00 UTC
    assert a.iloc[-1]["valid_at"] == pd.Timestamp("2026-11-22 12:00", tz="UTC")


def test_wlk_number_must_fit_the_code(wlk):
    assert [wlk.number_of(c) for c in ("XXAAT", "NWAAT", "XXAAF", "XXAZT", "XXZAT", "NWZZF")] == [1, 5, 6, 11, 21, 40]
    with pytest.raises(ValueError, match="does not fit"):
        wlk.parse(wlk_line("20260101", ["14 NWAAT"]))
    with pytest.raises(ValueError, match="unknown pair"):
        wlk.parse(wlk_line("20260101", ["15 OOAZT"]))
    with pytest.raises(ValueError, match="no WLK line"):
        wlk.parse("<pre>\nnothing here\n</pre>")


def test_wlk_fetch_keeps_the_runs_of_the_window(wlk, monkeypatch):
    text = "\n".join(wlk_line(d, ["15 NWAZT", " 5 NWAAT"]) for d in ("20261113", "20261114", "20261115"))
    monkeypatch.setattr(wlk, "_get", lambda: text)
    df = wlk.fetch(dt.datetime(2026, 11, 14, tzinfo=UTC), dt.datetime(2026, 11, 15, 12, tzinfo=UTC))
    assert df["init_time"].unique().tolist() == [pd.Timestamp("2026-11-14 12:00", tz="UTC")]
    assert len(df) == 2


# ---------------------------------------------------------------- GWL-REA

@pytest.fixture
def rea():
    return load("dwd_gwl_rea")


def test_rea_keeps_the_abbreviation_and_checks_the_number(rea):
    df = rea.parse([{"name": rea.NAME, "url": rea.URL, "body": b"1940-01-01;9;HM\n1940-01-02;11;BMz\n\n2026-06-30;30;TrW\n"}])
    assert df["delivery_date"].tolist() == [dt.date(1940, 1, 1), dt.date(1940, 1, 2), dt.date(2026, 6, 30)]
    assert df["gwl"].tolist() == ["HM", "BMz", "TrW"]
    with pytest.raises(ValueError, match="not in the list"):
        rea.parse_text("2026-01-01;10;BM\n")  # 10 is BMa in GWL-REA
    with pytest.raises(ValueError, match="twice"):
        rea.parse_text("2026-01-01;9;HM\n2026-01-01;9;HM\n")
    with pytest.raises(ValueError, match="not in the form"):
        rea.parse_text("Date;GWL number;GWL abbreviation\n2026-01-01;9;HM\n")


def test_rea_fails_when_a_newer_version_is_listed(rea, monkeypatch):
    listing = '<a href="../">../</a>\n<a href="v1.6/">v1.6/</a>\n<a href="v1.10/">v1.10/</a>\n'
    assert rea.newer_versions(listing) == ["v1.10"]
    assert rea.newer_versions('<a href="v1.5/">v1.5/</a><a href="v1.6/">v1.6/</a>') == []
    monkeypatch.setattr(rea, "_get", lambda url: listing.encode() if url == rea.ROOT else b"2026-01-01;9;HM\n")
    with pytest.raises(RuntimeError, match="v1.10 is published"):
        list(rea.download(None, None))
    monkeypatch.setattr(rea, "_get", lambda url: b'<a href="v1.6/">v1.6/</a>' if url == rea.ROOT else b"x")
    assert [a["name"] for a in rea.download(None, None)] == [rea.NAME]


# ---------------------------------------------------------------- Grams

@pytest.fixture
def grams():
    return load("grams_weather_regimes")


def grams_texts(steps: list[tuple[str, int, int, int]]) -> tuple[str, str]:
    """steps: (YYYYMMDD_HH, eof, maxiwr, lc). The hour count is computed from the date."""
    head = "WR index ...\n" + "-" * 40 + "\ntime in h since 19790101_00 | YYYYMMDD_HH | ...\n" + "-" * 40 + "\n\n"
    lc, iw = [head], [head]
    for s, eof, mx, lcv in steps:
        t = dt.datetime.strptime(s, "%Y%m%d_%H").replace(tzinfo=UTC)
        h = int((t - dt.datetime(1979, 1, 1, tzinfo=UTC)).total_seconds() // 3600)
        lc.append(f"{h} \t {s} \t {eof} \t {mx} \t {lcv} \n")
        iw.append(f"{h}     {s} \t" + " \t".join(f"{0.1 * k - 0.3:.8f}" for k in range(7)) + "\n")
    return "".join(lc), "".join(iw)


def test_grams_names_the_regimes_and_nulls_the_eof_zeros(grams):
    df = grams.parse(*grams_texts([("19790111_00", 3, 3, 3), ("19790111_03", 0, 3, 0), ("19790111_06", 7, 7, 7)]))
    assert df["valid_at"].tolist() == [pd.Timestamp(f"1979-01-11 {h:02d}:00", tz="UTC") for h in (0, 3, 6)]
    assert df["regime"].tolist() == ["ScTr", "no", "GL"]
    assert df["regime_max_index"].tolist() == ["ScTr", "ScTr", "GL"]
    assert [None if pd.isna(v) else v for v in df["regime_eof"]] == ["ScTr", None, "GL"]
    assert df.loc[0, "iwr_at"] == pytest.approx(-0.3) and df.loc[0, "iwr_gl"] == pytest.approx(0.3)


def test_grams_fails_on_a_gap_a_wrong_hour_count_or_files_that_differ(grams):
    lc, iw = grams_texts([("20260704_15", 0, 3, 0), ("20260704_21", 0, 3, 0)])
    with pytest.raises(ValueError, match="every 3 hours"):
        grams.parse(lc, iw)
    lc, iw = grams_texts([("20260704_18", 0, 3, 0)])
    with pytest.raises(ValueError, match="hour count"):
        grams.parse(lc.replace("416442", "416441"), iw)
    lc2, _ = grams_texts([("20260704_18", 0, 3, 0), ("20260704_21", 0, 3, 0)])
    with pytest.raises(ValueError, match="different steps"):
        grams.parse(lc2, iw)


def test_grams_follows_the_latest_release_and_checks_its_md5(grams):
    lc, iw = grams_texts([("20260704_18", 0, 3, 0), ("20260704_21", 0, 3, 4)])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("wr_data_package_V1.4/wr_data/WR_LCattribution.txt", lc)
        z.writestr("wr_data_package_V1.4/wr_data/WRI_projections.txt", iw)
        z.writestr("wr_data_package_V1.4/Readme.md", "readme")
    body = buf.getvalue()
    latest = {"id": 99, "metadata": {"version": "1.4"}, "links": {},
              "files": [{"key": "wr_data_package_V1.4.zip", "checksum": "md5:" + hashlib.md5(body).hexdigest(),
                         "links": {"self": "https://zenodo.example/zip"}},
                        {"key": "Readme_V1.4.md", "checksum": "md5:0", "links": {"self": "x"}}]}

    class Answer:
        def __init__(self, payload):
            self.status_code, self.payload = 200, payload
            self.content = payload if isinstance(payload, bytes) else b""

        def json(self):
            return self.payload

    class Session:
        def get(self, url, timeout):
            return Answer({grams.RECORD: {"links": {"latest": "https://zenodo.example/latest"}},
                           "https://zenodo.example/latest": latest,
                           "https://zenodo.example/zip": body}[url])

    version, got = grams.latest_zip(Session())
    assert version == "1.4"
    assert grams.parse_zip(got)["regime"].tolist() == ["no", "AR"]
    latest["files"][0]["checksum"] = "md5:deadbeef"
    with pytest.raises(RuntimeError, match="differs from Zenodo"):
        grams.latest_zip(Session())


# ---------------------------------------------------------------- Hess-Brezowsky

@pytest.fixture
def hb():
    return load("dwd_gwl_hess_brezowsky")


WD = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def day_line(d: dt.date, code: str, month_name: str = "September") -> str:
    return f"      {WD[d.weekday()]}, den {d.day:02d}. {month_name}            {code}              Kurzbeschreibung"


def september(codes: dict[int, str] | None = None) -> list[str]:
    codes = codes or {}
    return [day_line(dt.date(2026, 9, i), codes.get(i, "Wz")) for i in range(1, 31)]


def test_hb_parses_a_month_with_dwd_spellings(hb):
    lines = september({1: "WZ", 2: "TRW", 3: "Ü", 4: "hnfz", 5: "BM"})
    text = "Großwetterlage\n  September 2026\n  Ausgabe: 31.10.2026\n" + "\n".join(lines)
    df = hb.parse_month(text, "", 2026, 9)
    assert len(df) == 30 and df["issued"].unique().tolist() == [dt.date(2026, 10, 31)]
    first = df.set_index("delivery_date").loc[[dt.date(2026, 9, i) for i in range(1, 6)]]
    assert first["gwl"].tolist() == ["Wz", "TrW", "U", "HNFz", "BM"]
    assert first["grosswettertyp"].tolist() == ["W", "S", "U", "E", "HM"]
    assert first["circulation"].tolist() == ["zonal", "meridional", "transition", "meridional", "mixed"]
    assert [None if pd.isna(v) else v for v in first["cyclonality"]] == ["z", "z", None, "z", "a"]


def test_hb_takes_a_code_from_the_line_above_or_below(hb):
    lines = september()
    lines[19] = lines[19].replace("Wz", "  ")  # 20 September without its code ...
    lines.insert(19, " " * 40 + "TrM              Nordosten um.")  # ... which sits on the line above
    df = hb.parse_month("Ausgabe: 31.10.2026\n" + "\n".join(lines), "", 2026, 9)
    assert df.set_index("delivery_date").loc[dt.date(2026, 9, 20), "gwl"] == "TrM"
    lines = september()
    lines[5] = lines[5].replace("Wz", "  ")
    with pytest.raises(ValueError, match="no code for 2026-09-06"):
        hb.parse_month("Ausgabe: 31.10.2026\n" + "\n".join(lines), "", 2026, 9)


def test_hb_falls_back_to_the_plain_text_and_checks_the_month(hb):
    plain = "Ausgabe: 03.09.2019\n" + "\n".join(f"{WD[dt.date(2026, 9, i).weekday()]}, den {i:02d}. September Wz "
                                               for i in range(1, 31))
    assert len(hb.parse_month("Großwetterlage (rotated page lost)", plain, 2026, 9)) == 30
    lines = september()
    with pytest.raises(ValueError, match="29 day lines for 30 days"):
        hb.parse_month("Ausgabe: 31.10.2026\n" + "\n".join(lines[:-1]), "", 2026, 9)
    lines[0] = lines[0].replace("Dienstag", "Mittwoch")
    with pytest.raises(ValueError, match="printed as mittwoch"):
        hb.parse_month("Ausgabe: 31.10.2026\n" + "\n".join(lines), "", 2026, 9)
    with pytest.raises(ValueError, match="Ausgabe"):
        hb.parse_month("\n".join(september()), "", 2026, 9)


def test_hb_months_links_and_late_months(hb, monkeypatch):
    assert hb.months_of(dt.datetime(2009, 12, 15, tzinfo=UTC), dt.datetime(2010, 3, 1, tzinfo=UTC)) == \
        [(2010, 1), (2010, 2)]
    page = ('<a href="/DE/leistungen/grosswetterlage/2026/gwl_maerz.pdf;jsessionid=AB12?__blob=publicationFile'
            '&amp;v=3" title="x">März</a> <a href="/DE/leistungen/grosswetterlage/2026/gwl_zusammenfassung.pdf">')
    assert hb.links(page, 2026) == {3: "https://www.dwd.de/DE/leistungen/grosswetterlage/2026/gwl_maerz.pdf"
                                       "?__blob=publicationFile"}

    class Answer:
        status_code = 200

        def __init__(self, text="", content=b""):
            self.text, self.content = text, content

    def get(session, url):
        return Answer(text=page) if url.endswith(".html") else Answer(content=b"%PDF-1.4 ...")

    monkeypatch.setattr(hb, "_get", get)
    monkeypatch.setattr(hb.time, "sleep", lambda s: None)
    start, end = dt.datetime(2026, 3, 1, tzinfo=UTC), dt.datetime(2026, 5, 1, tzinfo=UTC)
    got = list(hb.download(start, end, today=dt.date(2026, 6, 1)))  # April is late by 32 days: not an error yet
    assert [a["name"] for a in got] == ["gwl_2026_03.pdf"]
    with pytest.raises(RuntimeError, match="no PDF .* for 2026-04"):
        list(hb.download(start, end, today=dt.date(2026, 8, 15)))
