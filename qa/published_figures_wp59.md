# Published figures of WP5.9: weather regimes and types

Collected and checked by Claude on 2026-11-16 (skills/add-dataset, step 8).
`qa/tools/published_check_wp59.py` holds every figure with its source, computes it on the stored
data with adele's engine, and with `--write` writes the figures that match as the datasets'
`checks.yaml`. 115 of 116 figures match; the one that differs is a known error in DWD's table.

| dataset | figures | match | in checks.yaml |
|---|---|---|---|
| `dwd_gwl_hess_brezowsky` | 68 | 67 | 67 |
| `dwd_gwl_rea` | 34 | 34 | 34 |
| `grams_weather_regimes` | 14 | 14 | 14 |
| `dwd_objective_weather_types` | 0 | | |

No document of Renaud was asked for yet (open).

## dwd_gwl_hess_brezowsky

**DWD's count tables.** Each monthly PDF prints, for the year so far, the days per type, per
Grosswettertyp and per circulation form; the column "Jahr" of the December PDF is the whole year.
The tool reads, for 2010-2025, the rows "zonale Zirkulation", "gemischte Zirkulation", "meridiane
Zirkulation" and "Übergangslage (Tage)" with pdftotext from the swissgrid project's copies of the
December PDFs (DWD's PDFs of 2025-12 and 2026-08 are byte for byte the same as those copies on
2026-11-16). 63 of 64 match. These figures come from the same PDFs as the days, so they test the
reading of the day lists and the mapping of each type to its circulation form, not the
classification.

- **Left out: meridional days of 2022.** DWD prints 161, adele counts 164. The December 2022 PDF
  prints HNa = 0 for December in its count table, while its own day list has 3 HNa days (the
  table then sums to 28 days for 31); the swissgrid project found the same. The day list is
  taken as correct, as in the descriptor's warning.

**wetterdienst.de, 2016-08-08** ("Wetterlagenklassifikation - ein anderer Blick auf den
bisherigen Sommer", Lars Kirchhübel, DWD Offenbach): in the subjective classification, June 2016
had 27 cyclonic days and July 2016 21, June 19 days of meridional circulation and July 13. All
four match, so the PDFs of June and July 2016 as adele holds them give the counts of August 2016.
The article's "zonale Luftzirkulation (48%)" for July is not a count of days (the article does
not say of what), and is left out. The winter article of the same series (2017-11-28) gives no
count.

## dwd_gwl_rea

James and Ostermöller 2026, "GWL-REA: A highly optimized numerical method for classifying
European Grosswetterlagen based on circulation and air mass considerations", EGUsphere preprint
(discussion started 2026-07-28), doi:10.5194/egusphere-2026-3911. The authors are DWD's.

- Table 1: the frequency of each of the 30 classes over 1940-2025 in percent, one decimal. All 30
  match within 0.05 (largest gap: SWa 5.657 against 5.7, HB 2.751 against 2.8: both round
  correctly).
- Section 2 (lines 319-321): BMz 3.2 % of the days of 1951-1987 and 4.2 % of 1988-2024 (adele
  3.248 and 4.247); BMz on 37 days in the summer of 2024 and 27 in 2022 (both exact, June to
  August).
- Not taken: Table 2 (groups GWG: some cyclonic classes go to two groups, a mapping that the
  paper draws but does not list), "no other summer exceeded 23 days" (a bound, not a value), the
  mean episode length "around 4.4 days".

## grams_weather_regimes

The headers of `wr_data/WR_lifecycle_information_<regime>.txt` in the V1.3 package: "clsfd EOF :
n/59860" (the 6-hourly steps of the clustering period 1979-01-11 to 2019-12-31 in each EOF
cluster) and "total mxI : n/223472" (the 3-hourly steps of the whole V1.3 period in which the
regime has the largest index). All 14 match exactly. The second kind is bound to V1.3's period in
the SQL (`valid_at < 2026-07-05`), so a later release leaves it unchanged unless it changes old
steps (V1.1 to V1.3 changed none of these).

Not taken: Grams 2026 (EGUsphere preprint doi:10.5194/egusphere-2025-6385) gives the yearly
frequency of each regime in brackets inside its Figure 5, an image (not readable as text), and a
table of the five longest life cycles per regime, which come from the life-cycle files (onset to
decay), not from the attribution per step that adele stores.

## dwd_objective_weather_types

No figure found. One search ("objektive Wetterlagenklassifikation" with counts of days); the two
articles of wetterdienst.de about the "Wetterlagenklassifikation" count days of the subjective
classification (used above for Hess-Brezowsky). Possible sources: DWD's Klimastatusbericht,
Bissolli and Dittmann 2001 (Meteorol. Z. 10, 253-260; class frequencies of 1979-1997, not read),
or Renaud's documents.
