# Ravone torrent (Bologna): overflow simulation summary

Open-data 2D shallow-water rain-on-grid simulation of the Ravone catchment (about 6.3 km²) and the urban reach, with the culvert modelled as a lumped capacity. **Illustrative and uncalibrated. Not a hazard map.**

## Method in brief

- **Terrain:** RER LiDAR DTM 5 m (EPSG:7791), run at 10 m (5 m checked).
- **Solver:** local-inertial shallow-water equations with Manning friction, written in NVIDIA Warp. It ran on the CPU here and should run on CUDA GPUs unchanged (untested).
- **Land cover:** ESA WorldCover 10 m. Built-up cells are 85% impervious with n = 0.08.
- **Losses:** constant infiltration (2 mm/h saturated, 10 mm/h dry) and 20 mm/h sewer drainage on built-up cells.
- **Culvert:** capacity 22 m³/s from the hill foot to Via Saragozza, 14 m³/s in the middle (assumed), 10 m³/s from Via Sabotino/Saffi onward. Surplus resurfaces on the street where capacity drops.
- **Rain return periods:** Gumbel fit for the Bologna gauge (historical, illustrative).

## How much rain makes it overflow

Rain intensity at which the peak inflow at the portal reaches the limit (rain depth in brackets):

| Soil | Storm | First spills (10 m³/s) | Portal reach full (22 m³/s) |
|---|---|---|---|
| Saturated | 30 min | 23 mm/h (11 mm) | 33 mm/h (16 mm) |
| Saturated | 1 h | 13 mm/h (13 mm, ~1 yr) | 19 mm/h (19 mm, ~1.5 yr) |
| Saturated | 3 h | 8 mm/h (24 mm, ~1.3 yr) | 15 mm/h (45 mm, ~11 yr) |
| Dry | 30 min | 32 mm/h (16 mm) | 42 mm/h (21 mm) |
| Dry | 1 h | 21 mm/h (21 mm, ~1.9 yr) | 27 mm/h (27 mm, ~3.5 yr) |
| Dry | 3 h | 16 mm/h (48 mm, ~15 yr) | 23 mm/h (69 mm, ~225 yr) |

![Thresholds](output/thresholds.png)

## Scenarios (10 m grid)

| Scenario | Portal peak | Corridor flooded | Total flooded |
|---|---|---|---|
| A: 36 mm in 3 h, saturated | 16.9 m³/s | 20.7 ha | 38.1 ha |
| B: October-2024-like, 71 mm in 3 h, saturated | 22.0 m³/s | 63.0 ha | 114.1 ha |
| C: 47 mm in 1 h, dry (~50-year storm) | 22.0 m³/s | 47.3 ha | 78.2 ha |

![City entrance comparison](output/city_entrance_comparison.png)

## Robustness checks

- **Middle culvert capacity (10, 14, 18 m³/s):** total flooded area changes by under 4%, corridor area by +2 to +10%. The portal peak and the rain thresholds do not depend on it. It only decides *where* the surplus resurfaces (Saragozza–Sabotino stretch versus downstream of Sabotino). See `output/sens_cap_mid.md`.
- **Grid (10 m versus 5 m), scenario B:** flooded area agrees within about 1%. Maximum depths are 15–20% deeper at 5 m, so use areas rather than peak depths. Scenario A, closer to the threshold, differs by about 11% in corridor area. See `output/city5m_B/`.
- **OSM buildings and roads (opt-in variant, scenario B):** whole-domain flooded area is 125 ha against 135 ha, partly because buildings can no longer hold water. Road flooding rises slightly and the worst streets stay the same. See `output/osm_B/`.
- **Surplus placement:** the backwater end-member (surplus kept at the portal) gives 34.5 ha (A) and 107 ha (B) total.

## Main caveats

- Uncalibrated, and no observed hydrographs were used. Published capacity figures: about 22 m³/s first reach, about 10 m³/s urban minimum.
- Soil state is a single constant infiltration rate.
- The 14 m³/s middle capacity is assumed.
- No unsteady or pressurised culvert flow and no emergency spillway to the Canale di Reno.
- At 10 m, streets are narrower than a cell, so street-level flow is only indicative.
- Rain return periods come from an old, illustrative Gumbel fit.

## Where things are

- Code: `ravone/`, run scripts in the project root, `README.md` for usage.
- Results: `output/` (`thresholds.md`, scenario folders `A_*`, `B_*`, `C_*`, `sens_*`, `city5m_*`, `osm_B`).
