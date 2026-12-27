# Published figures for the BFE PV datasets (WP5.6)

Collected on 2026-11-16 by Claude: one research agent with 25 web searches (German, French,
English; BFE, energeiaplus, SDSC, Swissolar, SRF, RTS, NZZ, Tages-Anzeiger, 24heures, watson,
LinkedIn), the SRF quotes checked again on the page. For `bfe_production_plants`, `bfe_pv_estimate`
and `bfe_pv_forecast`.

## bfe_production_plants: 3 checks, all pass

Source: SRF, "Solarstrom: Schweiz nutzt zehn Prozent der geeigneten Dachflächen", Pascal
Albisser, 2025-03-04 06:47,
https://www.srf.ch/news/schweiz/energiewende-schweiz-knackt-zehn-prozent-marke-bei-solarpotenzial.
Its box "Quellen": "Die Berechnungen stützen sich dabei auf Zahlen aus dem Datensatz
Elektrizitätsproduktionsanlagen (BFE)." and "Diesen Datensatz verwenden wir im Artikel ebenfalls
direkt, um die Anzahl Anlagen und installierte Leistung wiederzugeben." No date of the data
("Stand"): the register of about early March 2025.

| figure in the article | register of 2026-09-16 (adele, 2026-11-16) | used |
|---|---|---|
| all Swiss nuclear plants: 3'015 MW | 3,014.6 MW (Leibstadt 1,250, Gösgen 1,035, Beznau 2 x 364.8) | check `srf_nuclear_mw` |
| Giornico (TI), industrial roof: 3'082 kW | plant 318357, 3,082.18 kW, commissioned 2024-03-07 | check `srf_giornico_roof_kw` |
| Felsberg (GR), former quarry: 1'451 kW | plant 51853, 1,450.8 kW, freestanding, 2020-06-27 | check `srf_felsberg_quarry_kw` |
| 269'828 plants, 6'671 MW (PV, from the context) | 337,455 PV plants, 8,829.2 MW | no: the register grows |
| Kanton Bern 820'772 kW (PV) | 962,564 kW commissioned before 2025-03-01 | no: see below |
| Kanton Luzern 507'432 kW (PV) | 570,080 kW commissioned before 2025-03-01 | no: see below |
| Buttisholz (LU): 30 plants of 100 to 850 kW | 40 today, 32 of them commissioned before 2025-03-01 | no |

The difference in the cantons is a finding: the plants commissioned before March 2025 hold 17 %
more power in Bern (12 % in Luzern) in the register of September 2026 than in SRF's extract of
March 2025. Plants are registered months or years after their commissioning (the register's
warning on recent months says the same from the other side). A capacity series computed from one
state of the register understates the last one or two years.

Also found, not used: BFE's press release of 2021-04-08 on the launch of the register ("über
110'000 Anlagen", a total of 2021).

## bfe_pv_estimate: no published figure found

No source quotes a figure from the dashboard's PV estimate for a day or a period from 2026-07-12
on. BFE's posts (energeiaplus 2025-10-31 and 2026-07-28), the SDSC article and the launch release
hold no GWh figure. Media of summer and autumn 2026 used BFE's monthly electricity statistics
(PV July 2026 1,461 GWh, provisional), Energy-Charts or Swissolar's Solarmonitor 2026 (about 27 %
of consumption in July 2026, source not named). The dashboard's yearly PV figure (7,947.9 GWh for
2025) is the official statistic, not this estimate. The dashboard's PV page warns that national
totals from the regional estimate may differ from BFE's other statistics.

Not used: the model card of the PV segmentation (bfe-ogd.ch, 2025-12-15) and energeiaplus
2025-10-31 give the error of the inferred installed capacity (7 % per district, 25 % per
building), not of the production.

Ways left: the Tages-Anzeiger article on the drought of 2026 ("Solar rettet Schweizer
Strombilanz", paywall) and a Swissolar post on LinkedIn about a July record (not read). Or a
check across datasets (D34): the national estimate against `pronovo_production` or
`entsoe_generation` per day, with a band rather than a published figure (median ratio 2.1 to
Pronovo, August-September 2026). That is a plausibility test, not a published figure; not written.

## bfe_pv_forecast: no published figure found

No forecast quoted for a named day, no published evaluation of its accuracy. A BFH abstract
(EGU26/EMS2026) evaluates Swiss PV nowcasts, not this forecast.

## Searches that found nothing for these datasets

Record days of solar production in the dashboard (German, French), "Energiedashboard" with
Bezirk and Photovoltaik, Swissolar's releases of 2026, the eclipse of 2026-08-12 (no measured
Swiss figure), LinkedIn posts of BFE and SDSC, the Energie Reporter (its shares of roof potential
also depend on the roof dataset; its site answered 404), papers that use the register. Blocked:
opendata.swiss and its API (403), tagesanzeiger.ch, 24heures.ch and tdg.ch (paywall loops), the
storymap of the register and the release notes of the dashboard (JavaScript only).
