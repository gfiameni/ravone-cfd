# Ravone (Bologna) pluvial / culvert-overflow model

2D shallow-water rain-on-grid model of the Torrente Ravone catchment and its culverted
urban reach, to answer two questions:

1. **How much rain makes the Ravone overflow?**
2. **Where does the water go when it does?**

Runs on the Mac CPU or on an NVIDIA GPU (same code, via [NVIDIA Warp](https://github.com/NVIDIA/warp)).

## Method

| Component | Choice |
|---|---|
| Solver | Local-inertial shallow-water equations (de Almeida & Bates 2012, as in LISFLOOD-FP), Manning friction, wetting/drying, flux limiter. Mass conserved to < 0.01 %. |
| Terrain | Regione Emilia-Romagna DTM 5 m (LiDAR; includes the 2023 Comune di Bologna survey), CC BY 4.0, via WCS. Aggregated to the solver grid (default 10 m). |
| Domain | Contributing catchment of the upstream culvert portal (D8 on the depression-filled DTM, 6.3 km²; Arpae quotes ~7 km²) plus a 600 m buffer along the urban reach. Other cells are free outfalls. |
| Rain | Uniform in space; constant or triangular hyetographs. |
| Losses | Constant infiltration on pervious cells (the "soil saturation" knob: ~2 mm/h saturated, ~10 mm/h dry); minor sewer drainage of 20 mm/h on built-up cells. |
| Land cover | ESA WorldCover 10 m (built-up class → 85 % impervious, effective Manning n = 0.08 to mimic building blockage). |
| Culvert | Ravone alignment from OpenStreetMap. 1-D lumped conduit: surface water enters at the portal (unlimited) and via inlets along the culverted reaches (weir law). Capacity per reach 22 / 14 / 10 m³/s (see below). |

### Culvert capacity (the key unknown)

From Arpae-SIMC (*Ecoscienza* 5-6/2024) and the DICAM-Unibo study reported in the press (Oct 2024):

* first culvert reach (hill foot → Via Saragozza): **~22 m³/s**
* urban minimum (Via Sabotino/Saffi → Via del Chiù): **~10 m³/s**; first limited spills already at 8–10 m³/s,
  overtopping of the open urban reaches at 12–15 m³/s
* October 2024 inflow was estimated at 40–60 m³/s.

The per-reach values in between are **not public**; the model uses 22 → 14 → 10 m³/s with the reach boundaries
at the end of the first OSM culvert way and near Via Sabotino (`ravone/config.py`).
Two end-members for what happens to the surplus:

* default: surplus resurfaces at the reach where capacity drops;
* `--backwater`: every reach is limited by the downstream bottleneck, so the surplus stays at the portal.

## Usage

```bash
uv sync
uv run python -m ravone.fetch_data          # DTM + WorldCover (OSM buildings/roads are optional: --osm)
uv run python run_scenario.py --intensity 47 --duration 60 --infil 10      # one storm -> maps + time series
uv run python run_all_scans.py --workers 6  # threshold scan (soil x duration x intensity)
uv run python make_report.py                # thresholds table + figure -> output/
uv run python make_city_maps.py            # zoomed city-entrance maps (portal -> Via Sabotino) from existing output/*/hmax.npy, no re-simulation
```

On a GPU machine Warp picks CUDA automatically; use `--dx 5` for the full-resolution run.

## Validation / sanity checks

* Mass balance closes (rain = infiltration + sewer + outflow + culvert + stored) within a few m³ per 10⁵–10⁶ m³.
* Catchment response is linear for long storms: 1.73 m³/s per mm/h of rain above infiltration
  (6.3 km² / 3.6 = 1.75 expected).
* **October 2024 (19–20 Oct)**: 71 mm in 3 h at Paderno on saturated soil, estimated inflow 40–60 m³/s.
  Uncalibrated model, unconstrained conduit: **39 m³/s** for a uniform storm, **~70 m³/s** for a triangular storm
  with the same total, bracketing the estimate.

* **Grid convergence** (47 mm / 1 h storm, dx = 10 m vs 5 m): flooded corridor area 47.3 vs 48.4 ha (2 %),
  unconstrained peak inflow 42.9 vs 46.3 m³/s (8 %). The portal intake is defined by physical radius (25 m), not cell
  count: with a fixed 3×3 block the 5 m run lost most of the channel flow.

## Results (dx = 10 m, `output/`)

Rain intensity (constant) at which the peak inflow reaches the culvert limits; `output/thresholds.md`, `thresholds.png`:

| soil | storm | first spills (10 m³/s) | portal reach full (22 m³/s) |
|---|---|---|---|
| saturated (2 mm/h) | 1 h | 18 mm/h (18 mm, ~1.5 yr) | 22 mm/h (22 mm, ~2 yr) |
| saturated (2 mm/h) | 3 h | 8 mm/h (24 mm, ~1.3 yr) | 15 mm/h (45 mm, ~10 yr) |
| dry (10 mm/h) | 1 h | 26 mm/h (26 mm, ~3 yr) | 30 mm/h (30 mm, ~5 yr) |
| dry (10 mm/h) | 3 h | 16 mm/h (48 mm, ~15 yr) | 23 mm/h (69 mm, ~200 yr) |

Return periods use the historical Gumbel fit (see `ravone/idf.py`). 30-minute storms need 50-70 mm/h, but those
thresholds are upper bounds: the simulation stops 45 min after the rain, before slow hillslope flow has fully arrived.
Interpolation between sampled intensities is crude where the response jumps (1 h storms: ±2 mm/h).

Flood maps (`output/<scenario>/max_depth_urban.png`, `max_depth_overview.png`, `timeseries.png`):

| scenario | portal peak | flooded >10 cm near Ravone | notes |
|---|---|---|---|
| A: 12 mm/h x 3 h (36 mm), saturated | 16.9 m³/s | 20.7 ha | modest rain, overflow only because soil is saturated |
| B: Oct-2024-like, 71 mm / 3 h triangular, saturated | 22 m³/s (inflow demand ~70) | 63 ha | water ponds at the portal and in the Saragozza-Costa district, then collects downstream towards Prati di Caprara |
| C: 47 mm / 1 h (~50 yr), dry | 22 m³/s | 47 ha | |
| A/B `_backwater` | 10 m³/s | 19 / 55 ha | end-member: surplus stays at the portal; ~10 % less flooded area |

## Limitations (read before using the numbers)

* **Not calibrated** against observed hydrographs. Infiltration is a constant rate, antecedent saturation is a single knob,
  and it dominates the thresholds.
* The culvert is a quasi-steady lumped model: no 1-D unsteady flow, pressurised surges, debris/blockage, or the emergency
  spillway to the Canale di Reno at Via Sabotino.
* 10 m cells do not resolve streets and buildings; built-up cells use an effective roughness. Street-scale depths and
  flow paths are indicative only. Building footprints from OSM are supported (`--osm`) but were not used because the
  Overpass servers were unavailable.
* Rainfall return periods use a historical Bologna S.L. Gumbel fit (Univ. Bologna thesis, 2007): illustrative only.
  Recent events exceeded it. Use current Arpae / Autorità di Bacino del Reno curves for anything formal.
* Not a hazard map and not a basis for engineering or emergency decisions.
