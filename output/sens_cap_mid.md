# Sensitivity to the assumed middle-reach culvert capacity (`cap_mid`)

dx = 10 m, `cap_reach1` = 22 and `cap_lower` = 10 m³/s fixed; only `cap_mid` (Via Saragozza -> Via Sabotino) varies (default 14, an assumption). Scenarios as in `run_maps.py`. Not calibrated; indicative only.

Columns: **corridor flooded** = max simultaneous area with depth > 10 cm within 300 m of the alignment (the metric in the README), **total flooded** = same over the whole active domain (incl. hillside ponding), **union by reach** = area exceeding 10 cm at any time inside the corridor, attributed to the reach of the nearest alignment point (portal->Saragozza / Saragozza->Sabotino / Sabotino->outfall). **Surcharge** = volume returned to the surface where the conduit capacity drops (thousand m³).

| scen | cap_mid | portal peak (m³/s) | outfall peak (m³/s) | corridor flooded (ha) | total flooded (ha) | corridor union: portal-Saragozza / mid / lower (ha) | surcharge at capacity drops (10³ m³) | max mass err (m³) |
|---|---|---|---|---|---|---|---|---|
| A | 10 | 16.9 | 10.0 | 18.7 | 38.4 | 2.4 / 10.2 / 8.1 | -> 10: 55.5 | 6.3 |
| A | 14 (default) | 16.9 | 10.0 | 20.7 | 38.1 | 2.3 / 6.2 / 15.5 | -> 14: 24.7; -> 10: 30.3 | -0.4 |
| A | 18 | 16.9 | 10.0 | 22.0 | 39.6 | 2.3 / 0.7 / 21.9 | -> 18: 0.3; -> 10: 54.7 | -4.8 |
| B | 10 | 22.0 | 10.0 | 60.5 | 112.4 | 17.0 / 22.8 / 27.8 | -> 10: 108.6 | 17.5 |
| B | 14 (default) | 22.0 | 10.0 | 63.0 | 114.1 | 17.0 / 21.0 / 34.2 | -> 14: 71.9; -> 10: 36.6 | 17.9 |
| B | 18 | 22.0 | 10.0 | 65.2 | 116.3 | 16.9 / 18.9 / 39.3 | -> 18: 35.8; -> 10: 72.6 | 13.9 |
| C | 10 | 22.0 | 10.0 | 46.3 | 78.6 | 15.7 / 18.9 / 19.9 | -> 10: 59.6 | -0.0 |
| C | 14 (default) | 22.0 | 10.0 | 47.3 | 78.2 | 15.7 / 17.0 / 23.4 | -> 14: 39.6; -> 10: 20.0 | -0.7 |
| C | 18 | 22.0 | 10.0 | 48.4 | 79.0 | 15.6 / 14.2 / 28.4 | -> 18: 19.8; -> 10: 39.8 | -1.9 |

## Change relative to the default (cap_mid = 14)

| scen | cap_mid | Δ corridor flooded (ha, %) | Δ total flooded (ha, %) | Δ lower-reach union (ha) | Δ mid-reach union (ha) |
|---|---|---|---|---|---|
| A | 10 | -2.0 (-9.8 %) | +0.2 (+0.6 %) | -7.4 | +4.0 |
| A | 18 | +1.3 (+6.5 %) | +1.5 (+3.9 %) | +6.4 | -5.5 |
| B | 10 | -2.5 (-3.9 %) | -1.7 (-1.5 %) | -6.4 | +1.8 |
| B | 18 | +2.2 (+3.4 %) | +2.2 (+1.9 %) | +5.1 | -2.1 |
| C | 10 | -1.0 (-2.1 %) | +0.3 (+0.4 %) | -3.4 | +1.9 |
| C | 18 | +1.1 (+2.2 %) | +0.7 (+0.9 %) | +5.1 | -2.8 |

## Check: cap_mid = 14 vs the pre-existing runs in `output/`

| scen | existing corridor / total (ha) | sens_*_capmid14 corridor / total (ha) | existing portal peak | new |
|---|---|---|---|---|
| A | 20.68 / 38.11 | 20.68 / 38.11 | 16.90 | 16.90 |
| B | 62.99 / 114.11 | 62.99 / 114.11 | 22.00 | 22.00 |
| C | 47.30 / 78.25 | 47.30 / 78.25 | 22.00 | 22.00 |
