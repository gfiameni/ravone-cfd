"""Central configuration for the Ravone flood model.

All physical assumptions that are NOT measured data live here, so they are
explicit and easy to vary in sensitivity runs.
"""
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "output"

CRS = "EPSG:7791"  # RDN2008 / UTM 32N, native CRS of the RER DTM

# Study bounding box (WGS84 lon/lat). Covers the Ravone hill catchment, the
# culverted urban reach and the outfall towards the Reno.
BBOX_LONLAT = (11.255, 44.425, 11.360, 44.530)  # W, S, E, N

# Tight bbox of the active model region (catchment + urban reach); used for OSM data
BBOX_STUDY = (11.286, 44.438, 11.334, 44.524)

DTM_WCS = "https://servizigis.regione.emilia-romagna.it/wcs/dtm5x5"
DTM_COVERAGE = "DTM5X5_RDN32_RMD"
OVERPASS = "https://overpass-api.de/api/interpreter"
USER_AGENT = "ravone-cfd/0.1 (flood model research)"


@dataclass
class Params:
    """Model parameters. Defaults are plausible placeholders, NOT calibrated."""

    # Resolution used by the solver (m). Must be a multiple of 5 (DTM native).
    dx: float = 10.0

    # Surface roughness Manning n (s/m^1/3)
    n_pervious: float = 0.06
    n_impervious: float = 0.08   # effective roughness of built-up cells (streets + building blockage)
    n_building: float = 0.30  # buildings are also raised in the DEM

    # Building treatment: raise DEM by this many metres (acts as a wall)
    building_height: float = 8.0

    # Opt-in OSM variant only (terrain.build(..., osm_dir=...)): Manning n of street cells and of other
    # built-up cells (courtyards, gardens, yards) once buildings are modelled explicitly.
    osm_n_road: float = 0.035
    osm_n_urban_open: float = 0.05

    # Losses (mm/h)
    infiltration_pervious: float = 8.0   # saturated clay-loam hillside
    sewer_capacity_impervious: float = 20.0  # minor-drainage network capacity
    impervious_fraction_urban_landuse: float = 0.85

    # Culvert (Ravone tombinato) lumped model. Capacity varies along the conduit.
    # Sources: Arpae-SIMC (Ecoscienza 5-6/2024) and the DICAM-Unibo study reported
    # by the press (Oct 2024): first culvert reach ~22 m3/s, urban minimum ~10 m3/s,
    # 9 reaches in between, first limited spills already at 8-10 m3/s, overtopping of
    # the open urban reaches at 12-15 m3/s.  The intermediate value (14) and the exact
    # reach boundaries are ASSUMPTIONS (the per-reach values are not public).
    cap_reach1: float = 22.0    # m3/s, hill foot -> Via Saragozza (first OSM culvert way)
    cap_mid: float = 14.0       # m3/s, Via Saragozza -> Via Sabotino (assumed)
    cap_lower: float = 10.0     # m3/s, Via Sabotino/Saffi -> outfall (urban minimum)
    cap_scale: float = 1.0      # multiplier for sensitivity runs
    backwater: bool = False     # True: every reach is limited by the downstream bottleneck, so the
                                # surplus stays at the portal (extreme end-member); False: each reach
                                # has its own capacity and surplus resurfaces where capacity drops
    reach1_end_lonlat: tuple = (11.3203, 44.4923)  # end of first OSM culvert way
    sabotino_lonlat: tuple = (11.3226, 44.4995)  # start of the lower (bottleneck) reach
    inlet_weir_width: float = 2.0      # m per 5 m of culvert: grate/inlet intake
    inlet_weir_coeff: float = 1.7      # sqrt(m)/s
    portal_radius: float = 25.0        # m: surface cells within this radius of the portal feed the
                                       # culvert (physical size, so results converge with dx)
    portal_unlimited: bool = True      # open channel -> culvert portals take all
                                       # flow, limited only by culvert capacity

    # Numerics
    cfl: float = 0.6
    h_dry: float = 1e-3                # m
    dt_max: float = 2.0                # s
    theta: float = 0.9                 # local-inertial q-smoothing

    # Flood criteria
    flood_depth_threshold: float = 0.10  # m, "flooded" cell
    corridor_buffer: float = 300.0       # m around culvert to count as at-risk
    active_buffer: float = 600.0         # m around alignment kept active (besides catchment)


URBAN_LANDUSE = {
    "residential", "commercial", "industrial", "retail", "railway",
    "garages", "construction", "institutional", "education", "civic_admin",
}
