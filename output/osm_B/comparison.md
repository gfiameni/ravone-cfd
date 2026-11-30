# Scenario B: OSM-buildings variant (opt-in) vs WorldCover-only

| metric | WorldCover-only | OSM variant |
|---|---|---|
| flooded >0.10 m, whole active domain (ha) | 134.96 | 125.35 |
| flooded >0.10 m, culvert corridor 300 m (ha) | 72.17 | 67.32 |
| flooded >0.10 m, city window (ha) | 69.52 | 61.76 |
| flooded >0.10 m, city window excl. OSM building cells (ha) | 56.95 | 61.71 |
| flooded >0.50 m, city window (ha) | 21.54 | 17.65 |
| flooded >1.00 m, city window (ha) | 8.36 | 6.57 |
| max depth, city window (m) | 4.34 | 4.31 |
| mean depth of flooded cells, city window (m) | 0.50 | 0.48 |
| flooded >0.10 m on road cells (ha) | 7.67 | 8.49 |
| mean depth of flooded road cells (m) | 0.39 | 0.43 |
| peak Q at portal (m³/s) | 22.00 | 22.00 |
| max corridor flooded, time series (ha) | 62.99 | 59.55 |

Overlap of flooded cells (IoU): 0.74; both 110.6 ha, only WorldCover 24.4 ha, only OSM 14.8 ha; WorldCover-only flooding inside OSM building cells 15.0 ha.

Share of flooded cells that are road cells: WorldCover 5.7 % -> OSM 6.8 %; share of road cells flooded: 14.0 % -> 15.5 %.

## Named streets in the city window (max depth sampled every 10 m)

| street | length (m) | flooded % WC | flooded % OSM | mean max depth WC (m) | OSM (m) | p90 WC | p90 OSM |
|---|---|---|---|---|---|---|---|
| Via Tolmino | 710 | 89 | 97 | 0.24 | 0.22 | 0.38 | 0.29 |
| Via Luigi Valeriani | 640 | 97 | 91 | 0.31 | 0.34 | 0.60 | 0.56 |
| Via Antonio Zannoni | 580 | 100 | 98 | 0.34 | 0.35 | 0.47 | 0.45 |
| Via Andrea Costa | 1340 | 34 | 41 | 0.11 | 0.17 | 0.30 | 0.55 |
| Via Saragozza | 1480 | 12 | 32 | 0.04 | 0.12 | 0.12 | 0.37 |
| Via Felice Battaglia | 510 | 90 | 90 | 0.79 | 0.76 | 1.16 | 1.21 |
| Via del Timavo | 570 | 58 | 70 | 0.21 | 0.19 | 0.40 | 0.33 |
| Via di Ravone | 1380 | 23 | 27 | 0.11 | 0.13 | 0.36 | 0.46 |
| Via Pasubio | 530 | 66 | 64 | 0.22 | 0.20 | 0.48 | 0.46 |
| Via Valdossola | 510 | 73 | 67 | 0.19 | 0.19 | 0.28 | 0.32 |
| Via Carlo Francesco Dotti | 310 | 97 | 97 | 0.53 | 0.55 | 0.63 | 0.66 |
| Via Vittorio Veneto | 530 | 26 | 53 | 0.07 | 0.11 | 0.13 | 0.18 |
| Via delle Tofane | 330 | 97 | 85 | 0.25 | 0.21 | 0.37 | 0.30 |
| Via Montefiorino | 430 | 58 | 60 | 0.14 | 0.15 | 0.33 | 0.29 |
| Via Piave | 300 | 87 | 83 | 0.19 | 0.20 | 0.31 | 0.33 |
