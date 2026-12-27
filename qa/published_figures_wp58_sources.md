# Published figures for WP5.8 (meteoswiss_satellite, AERONET, EBAS)

Collected 2026-11-16 by a research agent (17 web searches, about 30 pages and PDFs read). Not
yet compared with adele's data. Each figure is marked:

- **exact**: the method is stated well enough to compute the same number from our rows;
- **approximate**: the method, the period or the instrument is unclear, so a tolerance or a
  question to the source is needed;
- **not usable**: found and read, but it cannot become a check (other period, other version,
  needs data that adele does not store). Listed so that nobody searches for it again.

Values from AERONET were read through WebFetch (a small model reads the CSV and returns a table).
Two fetches of the same rows agreed for March 2022, September 2023 and the counts of April 2024,
but two fetches of 8 April 2024 gave two different 440-870 Angstrom exponents. Before writing
checks, download the raw files with a script (URLs given) and take the values from them.

## 1. meteoswiss_satellite

### What was found

Very little. No MeteoSwiss document found states a value of the satellite grid (SIS, SISDIF, CFC)
or of SrelD at a named place for a stated period. The MeteoSwiss pages on the satellite
climatology and the climate bulletins are rendered by JavaScript or give station values only. Figures
from older HelioMont versions (Stöckli 2013, Castelli et al. 2014) cannot be reproduced with
v4.2.0, so they were not collected.

### Source: Product User Manual "MeteoSwiss Radiation Data v.4.2.0"

Doc. MeteoSwiss/PUM/MET/SWISSRAD, Edition 4.2, 10.10.2025.
URL: https://www.meteoschweiz.admin.ch/dam/jcr:b6f29546-3e6f-45a3-bc64-227d1d6b623c/ProdDoc_RADIATION.pdf
It names the validation report: "Sharma, V. (2025), Validation Report Meteosat Swiss Radiation
Edition 1, Technical Report MeteoSwiss, No. 289" (RD 2, 0.02° grid). That report was not found
online.

| # | value | what | page | class |
|---|---|---|---|---|
| S1 | 147.3 W/m² | SIS, "Mean W/m²" of the 27 stations at 0-500 m, ch02 grid | p. 18, Table 5 | approximate |
| S2 | 146.9 W/m² | same, 27 stations at 500-1500 m | p. 18, Table 5 | approximate |
| S3 | 161.2 W/m² | same, 19 stations above 1500 m | p. 18, Table 5 | approximate |
| S4 | -0.40 W/m² | SIS ch02 mean bias at Payerne, monthly averages 2010-2024 (R² 0.998, bias-corrected RMSE 4.52 W/m²) | p. 15, Table 3 | not usable (needs the station series) |
| S5 | 42.94 and 13.75 W/m² | bias-corrected RMSE of hourly and daily SIS at Payerne, ch02 | p. 15 | not usable (same) |
| S6 | -0.29 ± 5.41 W/m² | SIS mean bias over 73 stations, ch02 | p. 18, Table 4 | not usable (same) |

Quotes:
- Table 5 rows: "SIS 0-500 m 27 147.3 -0.13 5.76", "500-1500 m 27 146.9 -0.99 8.59",
  ">1500 m 19 161.2 +0.49 12.44" (columns: Elevation Band, Station Count, Mean W/m², Mean Bias
  W/m², Bias corrected RMSE W/m²). Caption: "Table 5: Performance by elevation bands."
- Table 3: "SIS (ch02) 0.998 4.52 W/m² -0.40 W/m²"; caption "Table 3: PAY station validation
  performance summary (monthly averages, 2010-2024)."
- "For hourly and daily measurements, the precision (bias corrected root mean square error, RMSE)
  is 42.94 W/m² and 13.75 W/m² for SIS [...] at the station Payerne for the 0.02 latitude and
  longitude grid."
- Table 4: "SIS 73 0.988 ± 0.011 8.54 ± 3.64 -0.29 ± 5.41".

Why S1-S3 are only approximate: Table 5 does not say whether "Mean W/m²" is the mean of the
satellite cells or of the station measurements, which 73 stations, or which period (Table 3 says
2010-2024; Table 5 says nothing). If Renaud or MeteoSwiss can give the station list and period,
the mean of our station cells over those years becomes a check. Since the mean bias is within
±1 W/m², the station mean and the satellite mean differ by less than 1 W/m², so a 1 W/m²
tolerance would cover both readings.

Conventions in the same manual that a check must follow (section 2.2, p. 21):
- "SEVIRI: the 0-hour mean is composed of 4 full disc scans starting at 0, 15, 30 and 45 minutes
  after 00:00 UTC" (so the hour is stamped at its start, UTC).
- "The hourly averaging is performed if at least one measurement is within the hourly interval.
  The daily mean is the mean of all hourly means if at least four valid hourly means are present.
  The monthly mean is the mean of all daily means if at least 20 valid daily means are present."
- "The SIS daily compositing, and only the SIS daily compositing, is more than a simple mean."
  The daily SIS is rebuilt from the clear-sky ratio of the valid slots. So a daily or monthly SIS
  that MeteoSwiss publishes is not the mean of the hourly SIS: a trap for any check built from
  MeteoSwiss's own D/M/Y files.

### Source: "Documentation of MeteoSwiss Grid-Data Products, Daily Relative Sunshine Duration: SrelD"

URL: https://www.meteoswiss.admin.ch/dam/jcr:981891db-30d1-47cc-a2e1-50c270bdaf22/ProdDoc_SrelD.pdf
(dated June 2026, "Current version: SrelD v1.0").

| # | value | what | class |
|---|---|---|---|
| R1 | 10 % (IQR 6-14 %) | median over winter days of the station-mean absolute error, cross-validation over 10 years | not usable (leave-one-out runs) |
| R2 | 7.5 % (IQR 6-9 %) | same for summer days | not usable |

Quote: "The median of the mean absolute error (averaged over all stations of a day) is 10%
relative sunshine duration for winter days with an interquartile range (50% of all days) of 6-14%.
For summer days the median of the mean absolute error is smaller (7.5%) and its interquartile range
is 6-9%."

Facts from the same document that matter for checks:
- "Daily relative sunshine duration in percent (%, midnight to midnight)": local or UTC midnight is
  not stated.
- "Averaging the daily analyses of SrelD does not reproduce SrelM and SrelY, because of
  non-linearities in the analysis procedure and because maximum sunshine duration varies in the
  course of a month/year." So a monthly mean of our SrelD rows must not be checked against SrelM.
- Grids: "ch02.lonlat, ch01r.swiss.lv95, ...".

### Possible route (not a published figure)

The only figures computed by MeteoSwiss from these exact grids are its own daily, monthly and
yearly files and the norms (Norm0420 for the ch02 grid, PUM Table 1). For SISDIF the stated rules
(mean of hourly means if at least 4, monthly mean of daily means if at least 20) can be followed
exactly; for SIS daily and for SrelD vs SrelM they cannot (see above). This would need the M or Y
files, which this agent did not fetch.

Not found: a Swiss or regional mean of satellite SIS for a stated year in a MeteoSwiss text; SrelD
values quoted in the climate bulletins (they quote stations, e.g. "zwischen 105 % und 168 %" of the
norm at the stations in July 2026); MeteoSwiss Technical Report No. 289.

## 2. AERONET (Davos, Payerne, Laegeren, Eriswil_TROPOS)

### Source: AERONET's own daily averages (web service print_web_data_v3, AVG=20)

Help page: https://aeronet.gsfc.nasa.gov/print_web_data_help_v3_new.html ("All points: AVG=10",
"Daily average: AVG=20"; levels AOD10/AOD15/AOD20, SDA10/SDA15/SDA20; "if_no_html": "1 - No HTML
formatting printed"). The help page does not say how daily averages are computed. AERONET's older
statistics page (V2, https://aeronet.gsfc.nasa.gov/new_web/V2/climo_new/explain/explain_new.html)
says "All averages are calculated using the time in GMT for the solar day", "A daily mean is
computed when more than three observations were available in a day", "Limits are not placed on
the number of days for the monthly averages" and "Yearly averages are not calculated when at
least one monthly average is missing".

How to reproduce one value from our points: take all points of the site and level whose UTC date
is the day (Davos at 9.8° E: the solar day lies inside the UTC day), average the column over the
points where it is not -999, and count them. The file's `N[<column>]` gives the count, so a check
can test the number of points as well as the mean.

What the service output showed:
- V3 daily averages exist for days with 1 or 2 points (Davos 2024-04-26: N=1; 2024-04-16: N=2),
  so the V2 rule "more than three observations" does not apply to V3.
- The service returned one day more on each side of the requested window (request 14-18 March 2022
  returned 13 and 19 March; request 1-31 March returned 28 February). Filter on the Date column.
- Instrument numbers change: Davos 941 (Feb 2021), 916 (Mar 2022), 915 (Sep-Oct 2023), 943
  (Apr 2024). With 943 the L2.0 AOD at 440 and 500 nm is -999.
- Monthly averages exist only as all-site archives:
  https://aeronet.gsfc.nasa.gov/data_push/V3/AOD/AOD_Level20_Monthly_V3.tar.gz (and Level15, SDA
  equivalents; listed at https://aeronet.gsfc.nasa.gov/new_web/download_all_v3_aod.html). Not
  fetched (no download from a subagent). Their averaging rule for V3 was not found.

#### A1. Davos, dust of 16 March 2022 (exact)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Davos&year=2022&month=3&day=14&year2=2022&month2=3&day2=17&AOD20=1&AVG=20&if_no_html=1
Header: "Version 3: AOD Level 2.0"; "Contact: PI=Natalia_Kouremeti". Instrument 916.

| date (UTC) | AOD_500nm | AOD_440nm | AOD_870nm | 440-870_Angstrom_Exponent | N[AOD_500nm] |
|---|---|---|---|---|---|
| 2022-03-14 | 0.043361 | 0.050642 | 0.018260 | 1.509784 | 71 |
| 2022-03-16 | 0.506522 | 0.507200 | 0.475346 | 0.099706 | 21 |

- **2022-03-15 has no daily average at Level 2.0 nor at Level 1.5** (same request with `AOD15=1`:
  rows 13, 14, 16 March only, identical values). A gap check: our points must hold no L1.5 or L2.0
  point at Davos with a UTC date of 15 March 2022.
- L1.5 and L2.0 give the same daily values for 13, 14 and 16 March (N 90, 71, 21).

#### A2. Davos, SDA on 16 March 2022 (exact)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Davos&year=2022&month=3&day=15&year2=2022&month2=3&day2=17&SDA20=1&AVG=20&if_no_html=1
Header: "Version 3: SDA Retrieval Level 2.0".

| date | Total_AOD_500nm[tau_a] | Fine_Mode_AOD_500nm[tau_f] | Coarse_Mode_AOD_500nm[tau_c] | FineModeFraction_500nm[eta] | N |
|---|---|---|---|---|---|
| 2022-03-14 | 0.042820 | 0.039667 | 0.003153 | 0.924545 | 71 |
| 2022-03-16 | 0.505858 | 0.115537 | 0.390321 | 0.230868 | 21 |

#### A3. Davos, all of March 2022, L2.0 (exact; count of days)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Davos&year=2022&month=3&day=1&year2=2022&month2=3&day2=31&AOD20=1&AVG=20&if_no_html=1

**24 days of March 2022 have an L2.0 daily average** (the output also held 28 February). Days
without: 15, 17, 18, 21 and 29-31 March. Values (AOD_500nm / 440-870 AE / N[AOD_500nm]):

| date | AOD_500nm | AE 440-870 | N | date | AOD_500nm | AE 440-870 | N |
|---|---|---|---|---|---|---|---|
| 03-01 | 0.030992 | 1.469637 | 87 | 03-14 | 0.043361 | 1.509784 | 71 |
| 03-02 | 0.079368 | 0.338900 | 10 | 03-16 | 0.506522 | 0.099706 | 21 |
| 03-03 | 0.034955 | 1.543594 | 77 | 03-19 | 0.107958 | 0.957291 | 93 |
| 03-04 | 0.139182 | 1.780611 | 46 | 03-20 | 0.112182 | 1.520201 | 109 |
| 03-05 | 0.036994 | 1.662119 | 104 | 03-22 | 0.051980 | 1.622581 | 115 |
| 03-06 | 0.113730 | 1.479163 | 77 | 03-23 | 0.032298 | 1.366322 | 112 |
| 03-07 | 0.051947 | 1.701452 | 102 | 03-24 | 0.031777 | 1.256918 | 113 |
| 03-08 | 0.029028 | 1.319743 | 34 | 03-25 | 0.083668 | 1.324280 | 102 |
| 03-09 | 0.029699 | 1.513662 | 103 | 03-26 | 0.183422 | 1.601361 | 110 |
| 03-10 | 0.023343 | 1.408224 | 105 | 03-27 | 0.090119 | 1.503192 | 112 |
| 03-11 | 0.122651 | 1.278857 | 55 | 03-28 | 0.152246 | 1.241025 | 114 |
| 03-12 | 0.151476 | 0.960726 | 15 | | | | |
| 03-13 | 0.055597 | 1.632847 | 90 | | | | |

Sum of N[AOD_500nm] over March 2022: 1,977 L2.0 points with AOD at 500 nm (computed here from
the table; check it on the raw file).

#### A4. Davos, dust of 6 February 2021 (exact)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Davos&year=2021&month=2&day=4&year2=2021&month2=2&day2=8&AOD20=1&AVG=20&if_no_html=1
Instrument 941, lev20.

| date | AOD_500nm | AOD_440nm | AOD_870nm | AE 440-870 | N[AOD_500nm] |
|---|---|---|---|---|---|
| 2021-02-04 | 0.066629 | 0.078010 | 0.038793 | 1.128187 | 7 |
| 2021-02-05 | 0.078507 | 0.084227 | 0.065767 | 0.434653 | 29 |
| 2021-02-08 | 0.030966 | 0.038317 | 0.015331 | 1.358272 | 59 |
| 2021-02-09 | 0.031560 | 0.038539 | 0.014406 | 1.440806 | 40 |

6 and 7 February 2021 (the peak at Jungfraujoch) have no L2.0 daily average.

#### A5. Davos, wildfire smoke of 1 October 2023 (exact)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Davos&year=2023&month=9&day=29&year2=2023&month2=10&day2=2&AOD20=1&AVG=20&if_no_html=1
Instrument 915, lev20.

| date | AOD_340nm | AOD_440nm | AOD_500nm | AOD_675nm | AOD_870nm | AE 440-870 | N[AOD_500nm] |
|---|---|---|---|---|---|---|---|
| 2023-09-29 | 0.068196 | 0.062002 | 0.055372 | 0.040626 | 0.030358 | 1.391201 | 109 |
| 2023-09-30 | 0.153493 | 0.137761 | 0.126067 | 0.099698 | 0.080111 | 0.836958 | 41 |
| 2023-10-01 | 0.439136 | 0.482579 | 0.485131 | 0.426153 | 0.323802 | 0.589711 | 127 |
| 2023-10-02 | 0.040225 | 0.040669 | 0.036535 | 0.029649 | 0.024872 | 0.741054 | 88 |

The peak at 500 nm on 1 October (AOD_500 > AOD_440 > AOD_340) is the feature that Masoom et al.
2026 describe (below).

#### A6. Davos, dust of 8-9 April 2024 (exact for AOD at 870 nm and N; AE not reliable)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Davos&year=2024&month=4&day=7&year2=2024&month2=4&day2=9&AOD20=1&AVG=20&if_no_html=1
Instrument 943, lev20; AOD_500nm, AOD_440nm and AOD_380nm are -999.

| date | AOD_1020nm | AOD_870nm | AOD_675nm | N[AOD_870nm] |
|---|---|---|---|---|
| 2024-04-06 | 0.028537 | 0.031210 | 0.035875 | 33 |
| 2024-04-08 | 0.338515 | 0.355963 | 0.376690 | 38 |
| 2024-04-09 | 0.522324 | 0.547031 | 0.573574 | 14 |

The 440-870 AE of 8 April came back as 0.060175 in one fetch and 0.158215 in another: take it from
the raw file. Days with few points (same instrument, request 15-27 April): 2024-04-16 AOD_870nm
0.014586, N=2; 2024-04-24 0.031040, N=4; 2024-04-26 0.030884, N=1.

#### A7. Laegeren, L1.5, early July 2023 (exact; the only Laegeren values read)

URL: https://aeronet.gsfc.nasa.gov/cgi-bin/print_web_data_v3?site=Laegeren&year=2023&month=7&day=1&year2=2023&month2=7&day2=10&AOD15=1&AVG=20&if_no_html=1
"Contact: PI=Alexander_Damm-Reiser"; instrument 1353; AOD_500nm and AOD_440nm -999.
AOD_870nm / N: 07-01 0.100401 / 19; 07-03 0.075664 / 54; 07-07 0.073233 / 116; 07-10 0.239284 /
66; 07-11 0.090291 / 110 (the other July days in the request have N of 3 to 85).

#### Sites without data where tried

- Payerne: no L2.0 daily average in 1-10 July 2018 nor in March 2022; no L1.5 in 10-20 March 2022;
  in June 2023 only 2 L1.5 days (instrument 1133, AOD_500nm -999; PI Giovanni_Martucci).
- Laegeren: no L2.0 in 10-20 March 2022.
- Eriswil_TROPOS: no L1.5 in 1-12 April 2024.
- AERONET site list (https://aeronet.gsfc.nasa.gov/aeronet_locations_v3.txt): "Payerne,6.942019,
  46.812408,491", "Laegeren,8.364352,47.478349,763", "Eriswil_TROPOS,7.872918,47.070514,921",
  "Davos,9.843690,46.812810,1589" (also "JUNGFRAU").

### Published papers (AERONET)

| # | value | source | class |
|---|---|---|---|
| P1 | "the cases of AOD being above 0.5 is only 1 % of the total measurements" at Davos, 2004-2022 | Masoom et al. 2026, ACP 26, 10801, https://acp.copernicus.org/articles/26/10801/2026/ | not usable (2004-2022, instrument not stated in the part read) |
| P2 | AOD trend at Davos -0.017 per decade (501 nm, PFR), CIMEL-PFR difference 0.0005 | Karanikolas et al. 2022, AMT 15, 5667 | not usable (2007-2019, a trend) |
| P3 | 33,197 synchronous CIMEL-PFR measurements at 500/501 nm, 114 valid months, 2007-2019 (Table 1) | same | not usable (period) |

Not found: an AERONET-computed annual or multi-year mean at Davos or Payerne for a period after
2015; AERONET's "Monthly averages" page per site (only the all-site archive exists).

## 3. EBAS (GAW-PFR AOD at Davos and Jungfraujoch; JFJ nephelometer and AE33)

### E1. Laj et al. 2020: JFJ TSI 3563 scattering in 2017 (exact for the year)

Laj, P. et al.: A global analysis of climate-relevant aerosol properties retrieved from the network
of Global Atmosphere Watch (GAW) near-surface observatories, AMT 13, 4353-4392, 2020,
doi:10.5194/amt-13-4353-2020. Supplement Table S2:
https://amt.copernicus.org/articles/13/4353/2020/amt-13-4353-2020-supplement.pdf

Method (paper, Sect. 6.1, pp. 4371-4372): hourly data from EBAS, reference year 2017 (2016 only where
2017 coverage was below 75 %, "indicated in Tables S1 and S2"; JFJ has no mark), statistics
"only reported when data availability is above 75 %", scattering "at 550 nm for the TSI",
"only scattering coefficients associated with a sample relative humidity less than or equal to
50 % were used", values at "273.15 K, 1013.25 hPa"; seasons "December-February, March-May,
June-August, and September-November".

Table S2 row, verbatim: "JFJ TSI 3563 93% 91% 82% 100% 99% 0.91 0.14 8.73 0.39 0.09 1.9 1.3
0.21 8.57 4.2 0.44 13.15 0.54 0.12 3.5" (columns: availability Year, DJF, MAM, JJA, SON; then
median, q10, q90 of σsp in Mm⁻¹ for Year, DJF, MAM, JJA, SON).

| # | value | what | class |
|---|---|---|---|
| E1a | 93 % | share of the hours of 2017 with a valid σsp at 550 nm (tests gaps) | exact |
| E1b | 0.91 Mm⁻¹ | median of hourly σsp 550 nm, 2017 | exact |
| E1c | 0.14 / 8.73 Mm⁻¹ | 10th / 90th percentile, 2017 | exact |
| E1d | 1.3 / 0.21 / 8.57 | MAM 2017 median / q10 / q90 (availability 82 %) | exact |
| E1e | 4.2 / 0.44 / 13.15 | JJA 2017 (availability 100 %) | exact |
| E1f | 0.54 / 0.12 / 3.5 | SON 2017 (availability 99 %) | exact |
| E1g | 0.39 / 0.09 / 1.9 | DJF (availability 91 %): Jan-Feb and Dec 2017, or Dec 2016-Feb 2017? not stated | approximate |

Risks: EBAS may hold a newer version of the 2017 data than the one downloaded about 2019; the
RH ≤ 50 % filter needs the RH column (EBAS nephelometer files carry the sample RH).
Absorption (Table S1) at JFJ is from the MAAP ("JFJ MAAP 88% ... 0.09 0.02 0.56 ..."), not the
AE33: not usable for our AE33 series (the paper: "data from Aethalometer AE33 [...] were not used
in this study").

### E2. Collaud Coen et al. 2026: Saharan dust hours at JFJ (approximate)

Collaud Coen, M. et al.: Detection and climatology of Saharan dust frequency and mass at the
Jungfraujoch (3580 m a.s.l., Switzerland), ACP 26, 1623-1645, 2026,
https://acp.copernicus.org/articles/26/1623/2026/acp-26-1623-2026.pdf; supplement
https://acp.copernicus.org/articles/26/1623/2026/acp-26-1623-2026-supplement.pdf

Method: optical method, a dust hour where the SSA Ångström exponent (fit over the nephelometer
wavelengths, AE33 interpolated to them) is negative; "a latency period of 4 h with a negative
SSAAE [...] was recommended to launch the SDE alert"; noise thresholds "0.05 M m−1 [...] for the
absorption coefficient" and "0.6 M m−1 at 550 nm [...] for hourly scattering coefficient"; "All
these SDEs detection methods [...] are based on hourly data." Instruments: TSI nephelometer (450,
550, 700 nm) and "an AE33 since the 15 October 2014". Data availability: "Aerosol in-situ data are
available at the World Data Center for Aerosol (https://ebas.nilu.no/ ...)". The paper does not
say that EBAS flag 410 is set by this method or with which threshold and minimum duration: the
relation to flag 410 is the open question, so all counts below are approximate.

Table 2 (year 2020, noise thresholds), verbatim: "TSI-AE33 751 633 458 318 176" (columns: Nb
hours with SD in 2020, events of ≥ 4h, ≥ 6h, ≥ 12 h, ≥ 24 h, ≥ 48 h).

| # | value | what | page |
|---|---|---|---|
| E2a | 751 / 633 / 458 / 318 / 176 h | dust hours in 2020, TSI-AE33, noise thresholds, events of at least 4 / 6 / 12 / 24 / 48 h | p. 1630, Table 2 |
| E2b | 914 / 700 / 478 / 325 / 178 h | same, no threshold ("TSI-AE33 914 700 478 325 178") | supplement Table S3 |
| E2c | 625 / 556 / 421 / 306 / 172 h | same, conservative thresholds (σsp > 1 Mm⁻¹, σap > 0.1 Mm⁻¹) | supplement Table S4 |
| E2d | 133 / 119 / 67 / 0 / 0 h | 1 Aug 2018-31 Jul 2019, TSI-AE33, noise thresholds | p. 1629, Table 1 |
| E2e | 274 / 183 / 67 / 0 / 0 h | same period, no threshold | supplement Table S1 |
| E2f | 106 / 100 / 67 / 0 / 0 h | same period, conservative thresholds | supplement Table S2 |
| E2g | 123, 213, 310 h | January, February, April 2022: "January, February and April 2022 with 123, 213 and 310 h with SD at the JFJ" (minimum duration not stated) | p. 1638-1639 |
| E2h | -0.035 | median SAE during dust: "The median SAE value at the JFJ is about zero (−0.035 measured with the TSI) with inter-quartiles ranges of 0.55 and −0.35" (period not stated) | p. 1635 |
| E2i | 0.91 | "a high median SSA of 0.91 during SDEs" (wavelength and period not stated) | p. 1635 |
| E2j | 1.37 | "the median AAE values estimated from AE31 and AE33, 1.31 and 1.37 respectively" (period not stated) | p. 1635 |

Trap tests: E2a/E2b give a count of flagged hours for one year; the ≥ 24 h column needs runs of
consecutive flagged hours, so it tests the stamps and the gaps. A first comparison: count the
hours with flag 410 in 2020 and see whether it lands near 914 (no threshold), 751 or 625.

Context (not checks): the strongest events "in February 2021 and March 2022, leading to daily PM10
masses of 215 and 112 µg m−3 , as well as hourly maxima of 767 and 375 µg m−3" (PM10 is not in our
EBAS selection); "SD events (SDE) occur 30 to 150 times each year".

### E3. MeteoSwiss list of the latest dust events at JFJ (approximate)

Page (JavaScript, read with PinchTab on 2026-11-16):
https://www.meteoschweiz.admin.ch/service-und-publikationen/applikationen/saharastaub-ereignisse.html
"Die jüngsten am Jungfraujoch gemessenen Ereignisse sind nachfolgend aufgeführt." Columns START,
ENDE, DAUER, MASSENKONZENTRATION ("* Die Massenkonzentration entspricht der Gesamtkonzentration
der Partikel mit Durchmessern zwischen 400 nm und 25 μm während dem ganzen Ereignis."). The time
zone is not stated (probably local time). The list is a moving window: these rows will be gone
later.

| start | end | duration | mass |
|---|---|---|---|
| 21.10.2026, 03:00 | - | keine Daten (Stationsausfall) | - |
| 13.10.2026, 08:00 | 13.10.2026, 13:00 | 5 Stunden | 3.95 µg/m³ |
| 26.09.2026, 17:00 | 26.09.2026, 22:00 | 5 Stunden | 11.96 µg/m³ |
| 23.09.2026, 09:00 | 23.09.2026, 15:00 | 6 Stunden | 10.32 µg/m³ |
| 22.09.2026, 09:00 | 22.09.2026, 14:00 | 5 Stunden | 6.48 µg/m³ |
| 21.09.2026, 10:00 | 22.09.2026, 00:00 | 14 Stunden | 25.65 µg/m³ |
| 20.09.2026, 18:00 | 21.09.2026, 05:00 | 11 Stunden | 7.17 µg/m³ |
| 20.09.2026, 09:00 | 20.09.2026, 17:00 | 8 Stunden | 8.44 µg/m³ |
| 19.09.2026, 09:00 | 19.09.2026, 14:00 | 5 Stunden | 3.51 µg/m³ |
| 18.09.2026, 21:00 | 19.09.2026, 03:00 | 6 Stunden | 1.23 µg/m³ |

Usable only if our EBAS series holds 2026 with flag 410 (near-real-time data). It would test the
stamps: the duration equals end minus start, so the flagged hours are probably start .. end-1h in
the page's time zone; a shift of 1 or 2 hours against our UTC stamps would show. The mass comes from
a size spectrometer, not from our series.

### E4. MeteoSwiss page "Saharastaub" (approximate, a range)

https://www.meteoschweiz.admin.ch/wetter/wetter-und-klima-von-a-bis-z/saharastaub.html (read with
PinchTab): "Jedes Jahr werden zwischen 10 und 35 Ereignisse gemessen. Das entspricht zwischen 200
und 650 Stunden, in denen Saharastaub am Jungfraujoch erfasst wird." Also "Fast die Hälfte der
Saharastaub-Ereignisse dauern nur wenige Stunden, während sich ein Viertel über mehr als einen Tag
erstreckt" and "Seit 2001 [...] mit einer stündlichen Auflösung erfasst". A plausibility range for
the yearly count of flag 410 hours, not a check. It does not agree with the paper's "30 to 150"
events per year (another counting rule).

### E5. Masoom et al. 2026: wildfire smoke at JFJ, 30 September-1 October 2023 (approximate)

Masoom, A. et al.: Long range transport of Canadian wildfire smoke to Europe in 2023, ACP 26,
10801, 2026, https://acp.copernicus.org/articles/26/10801/2026/ (HTML read; the PDF is above
10 MB).

| # | value | what | class |
|---|---|---|---|
| E5a | 366 Mm⁻¹ | maximum σsp at 550 nm at JFJ during the plume: "Aerosol scattering and absorption coefficients at 550 nm were up to 366 and 19 Mm−1, respectively" | approximate (time resolution not stated) |
| E5b | 19 Mm⁻¹ | maximum σap at 550 nm (AE33 has no 550 nm channel: interpolated) | approximate |
| E5c | 09:00 on 30 September 2023 | "The peak of the plume occurred at 09:00 on 30 September" (Table B1 caption; time zone not stated, Fig. 5 says "09:00 UTC on 30 September 2023") | approximate |
| E5d | SSAAE ≈ -0.10 | "SSA Ångström exponents were approximately −0.10 during the plume period", which "led to a false trigger of the JFJ SDE alert" | approximate |

Periods in Table B1: "before" 13:00 29 September-07:00 30 September, "during" 07:00 30 September-
08:00 1 October. Table B1 values are an image (not read). A check: the hour of the maximum σsp
550 nm in 29 Sep-2 Oct 2023 and its value; and whether flag 410 is set on these hours (a
documented false alarm).

### GAW-PFR AOD at Davos and Jungfraujoch (2014-2025): not found

| value | source | why not usable |
|---|---|---|
| JFJ mean AOD 500 nm 0.029; "AEs JFJ, MLO and DAV were found to be 1.3 to 1.4" | Kazadzis, Kouremeti, Gröbner: The GAW-PFR Network for Aerosol Optical Depth long term measurements, final report (MeteoSwiss funding 11.2018-03.2021), https://www.meteoswiss.admin.ch/dam/jcr:7727a1c7-cbbb-47c7-93f8-c8aa7e62f735/Final-Report-GAW-Precision-filter-Radiometer-Network.pdf | period 1999-2019 for JFJ, 2003-2019 for DAV |
| map labels "Mean AOD 500nm, Ang. Exponent, AOD trend per decade" per station | Kazadzis et al., poster "20 years of AOD trends from the GAW-PFR network and collocated measurements with AERONET", AERONET Science and Applications Exchange 2024 | labels cannot be matched to stations in the text; full period |
| "Mean AODs at 500nm were from 0.01 up to 0.1" | EGU23-2340 | a range over all stations |
| Davos PFR trends | Karanikolas et al. 2022 | 2007-2019, trends |

The PMOD/WRC climatology page (https://www.pmodwrc.ch/en/world-radiation-center-2/worcc/gaw-pfr/climatology/)
shows only plots (monthly and daily medians), no numbers.

### Found but not usable (in situ)

- Brunner et al. 2021, ACP 21, 18029 (https://acp.copernicus.org/articles/21/18029/2021/): 26
  dust events covering about 17 % of February-December 2020 at JFJ, from four tracers combined (not
  the optical flag alone).
- Bukowiecki et al. 2016 and Collaud Coen et al. 2011: periods before 2015.

## Searches run (17 of about 40 allowed)

| # | query | result |
|---|---|---|
| 1 | Collaud Coen 2026 ACP 26 1623 Saharan dust Jungfraujoch | the paper and supplement: E2 |
| 2 | MeteoSwiss satellite climate data record SIS ... validation station bias v4.2 | PUM v4.2.0 (S1-S6) |
| 3 | AERONET Davos AOD 500 nm annual mean Angstrom exponent climatology | AERONET V2 statistics page, GAW-PFR poster and final report |
| 4 | MeteoSchweiz Strahlungskarte Satellit Globalstrahlung Jahresmittel ... HelioMont | climate normals 2004-2020 grid (opendata.swiss, 403 to WebFetch); no figure |
| 5 | MeteoSwiss Technical Report 289 Sharma validation | only the citation in the PUM |
| 6 | MeteoSwiss SrelD relative sunshine duration grid product documentation | ProdDoc SrelD (R1, R2, traps) |
| 7 | Klimabulletin ... relative Sonnenscheindauer ... Satellit | bulletins quote stations only |
| 8 | Jungfraujoch median scattering ... AE33 annual | nothing for 2015+ |
| 9 | Laj 2020 global analysis ... JFJ median scattering table | Laj et al. 2020: E1 |
| 10 | Saharan dust March 2022 Switzerland AERONET Davos Payerne AOD | no site figure; went to AERONET directly (A1-A3) |
| 11 | Saharan dust February 2021 Switzerland sun photometer AOD Davos | PM10 only; Brunner et al. 2021 |
| 12 | AERONET version 3 daily average monthly average computation | only V1/V2 rules |
| 13 | Masoom 2025 Jungfraujoch biomass burning September 2023 | Masoom et al. 2026: E5, A5 |
| 14 | GAW-PFR Jungfraujoch Davos AOD 500 nm mean 2015 2020 2023 | PFR final report (1999-2019), not usable |
| 15 | MeteoSchweiz Saharastaubereignisse Jungfraujoch Anzahl pro Jahr | MeteoSwiss pages: E3, E4 (read with PinchTab) |
| 16 | Klimabulletin Jahr Globalstrahlung Satellitendaten 2004 Norm | nothing |
| 17 | "Jungfraujoch" AE33 absorption coefficient median 2016-2019 | nothing |

Pages that WebFetch could not read: opendata.swiss and its CKAN API (403); the MeteoSwiss pages on
Saharan dust and on the satellite climatology (JavaScript; the dust pages were read with PinchTab,
the satellite page was not retried); Masoom et al. 2026 PDF and preprint (above 10 MB).
