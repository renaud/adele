# Published figures against solar_eclipses

Written 2026-11-16 by Claude (WP5.8). The published local circumstances were collected and read
by the swissgrid project on 2026-10-31 (`data/calendar/eclipses.csv`, columns `published_check`
and `published_check_url`; `data/calendar/README.md`, QA 3). The 18 checks of
`datasets/solar_eclipses/checks.yaml` pass on adele's table of 2026-11-16.

| eclipse, place | source | published | adele |
|---|---|---|---|
| 2015-03-20 Bern | Espenak, EclipseWise Table 2a | 08:24, 09:32, 10:44 UT; magnitude 0.751; obscuration 0.696 | 08:24:25, 09:32:13, 10:43:59; 0.751; 0.696 |
| 2021-06-10 Bern | Blick | maximum 12:17 CEST | 10:17:43 UT |
| 2022-10-25 Zurich | wetter.tv | maximum 12:11 CEST | 10:11:21 UT |
| 2025-03-29 Bern | Star Walk | maximum 12:04 CET; 14.06 % | 11:04:52 UT; 0.141 |
| 2026-08-12 Bern | Goetheanum viewing guide | 19:25, 20:19, 21:10 CEST; 91.4 % | 17:25:24, 18:19:01, 19:09:49 UT; 0.914 |
| 2026-08-12 Zurich | Goetheanum viewing guide | 90.6 % | 0.906 |
| 2027-08-02 Bern | X. Jubier, eclipse-solaire.fr | 10:02, 11:06, 12:13 CEST; 57 % | 08:02:14, 09:06:11, 10:13:23 UT; 0.571 |

The maxima of 2021 and 2025 are 0.72 and 0.87 minutes after the published minute: the news pages
truncate rather than round, it seems, so their tolerance is 1 minute (0.5 for Espenak's table).

Left out: the Blick range "6 to 7 percent" (adele 0.066), freizeit.ch's "15 to 25 percent" for
2022, Star Walk's magnitude 0.243 (adele 0.244), and the Goetheanum's sun height of 3.7 degrees
at the 2026 maximum (with refraction; adele's 3.4 is geometric).

The eclipses before 2015 and after 2027 (2003, 2005, 2006, 2008, 2011, 2028 to 2039) have no
check yet; Espenak's EclipseWise tables of local circumstances exist for most of them.
