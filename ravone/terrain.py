"""Build model inputs (DEM, roughness, losses, culvert chain) from raw data."""
import json
from dataclasses import dataclass

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio import features
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject
from scipy import ndimage
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import transform as shp_transform

from .config import CRS, DATA, URBAN_LANDUSE, Params
from .hydro import contributing_catchment

_tr = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform


def _load_elements(name, subdir=None):
    p = (DATA / subdir / name) if subdir else (DATA / name)
    if not p.exists():
        return []
    return json.load(open(p))["elements"]


def _geom(el):
    pts = [(g["lon"], g["lat"]) for g in el.get("geometry", [])]
    if len(pts) < 2:
        return None
    ls = LineString(pts)
    return shp_transform(_tr, ls)


def _poly(el):
    g = _geom(el)
    if g is None:
        return None
    c = list(g.coords)
    if len(c) < 4 or c[0] != c[-1]:
        return None
    p = Polygon(c)
    return p if p.is_valid and not p.is_empty else p.buffer(0)


def _aggregate(a, f, how="mean"):
    r, c = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    b = a[:r, :c].reshape(r // f, f, c // f, f)
    return b.mean(axis=(1, 3)) if how == "mean" else b.min(axis=(1, 3))


@dataclass
class Domain:
    z: np.ndarray            # bed elevation incl. buildings (m)
    z_ground: np.ndarray     # without buildings
    manning: np.ndarray
    loss_mps: np.ndarray
    imperv: np.ndarray
    building: np.ndarray
    active: np.ndarray
    corridor: np.ndarray
    culvert: dict
    transform: Affine
    dx: float
    chain_xy: np.ndarray     # (N,2) projected coords of the Ravone alignment, upstream->downstream
    chain_is_culvert: np.ndarray
    catchment: np.ndarray = None
    road: np.ndarray = None  # only set by the opt-in OSM variant (build(..., osm_dir=...))


def ravone_chain():
    """Stitch OSM Ravone ways into one polyline ordered upstream -> downstream."""
    els = [e for e in _load_elements("ravone_osm.json") if e["type"] == "way"]
    segs = []
    for e in els:
        g = _geom(e)
        if g is None:
            continue
        segs.append((np.array(g.coords), e["tags"].get("tunnel") == "culvert"))
    # order by (approximate) latitude of the segment midpoint: the stream flows
    # south -> north overall (checked against the DTM: elevation decreases).
    # Within a segment make sure direction follows the elevation drop.
    return segs


def build(params: Params, buildings=True, corridor_buffer=None, osm_dir=None) -> Domain:
    """osm_dir=None (default): behaviour unchanged.
    osm_dir="osm_extract" (opt-in): read buildings_osm.json / roads_osm.json / landuse_osm.json from
    data/<osm_dir>/, raise building footprints by params.building_height and derive imperviousness
    and Manning n from OSM buildings / roads / landuse (roads n = osm_n_road, other built-up
    cells n = osm_n_urban_open instead of the 0.08 'effective' value, buildings n_building)."""
    p = params
    ld = lambda name: _load_elements(name, osm_dir)
    src = rasterio.open(DATA / "dtm5.tif")
    dtm = src.read(1).astype(np.float32)
    t0 = src.transform
    f = int(round(p.dx / 5))
    assert abs(f * 5 - p.dx) < 1e-6
    dx = p.dx
    ny, nx = (dtm.shape[0] // f) * f, (dtm.shape[1] // f) * f
    tr = Affine(dx, 0, t0.c, 0, -dx, t0.f)
    shape_hi = (dtm.shape[0], dtm.shape[1])
    tr5 = t0

    # --- land cover at native 5 m ---------------------------------------
    bld = np.zeros(shape_hi, dtype=np.uint8)
    imp = np.zeros(shape_hi, dtype=np.float32)

    lu = ld("landuse_osm.json")
    shapes_imp = []
    for el in lu:
        t = el.get("tags", {})
        pg = _poly(el)
        if pg is None:
            continue
        if t.get("landuse") in URBAN_LANDUSE:
            shapes_imp.append((pg, p.impervious_fraction_urban_landuse))
    if shapes_imp:
        imp = features.rasterize(shapes_imp, out_shape=shape_hi, transform=tr5,
                                 fill=0, dtype="float32")

    bl = ld("buildings_osm.json") if buildings else []
    bshapes = [(g, 1) for g in (_poly(e) for e in bl) if g is not None]
    if bshapes:
        bld = features.rasterize(bshapes, out_shape=shape_hi, transform=tr5, fill=0, dtype="uint8")
    rd = ld("roads_osm.json")
    wid = {"motorway": 20, "trunk": 16, "primary": 14, "secondary": 12, "tertiary": 10,
           "residential": 8, "unclassified": 7, "service": 5, "living_street": 6}
    if osm_dir:  # extra classes present in the extract (opt-in variant only)
        wid.update({"motorway_link": 8, "trunk_link": 8, "primary_link": 8, "secondary_link": 7,
                    "tertiary_link": 6, "pedestrian": 5})
    rshapes = []
    for e in rd:
        if osm_dir and (e["tags"].get("tunnel") in ("yes", "culvert", "building_passage")):
            continue  # roads in tunnels do not exist on the surface
        g = _geom(e)
        if g is None:
            continue
        w = wid.get(e["tags"].get("highway"), 6)
        rshapes.append((g.buffer(w / 2.0), 1))
    road = np.zeros(shape_hi, dtype=np.uint8)
    if rshapes:
        road = features.rasterize(rshapes, out_shape=shape_hi, transform=tr5, fill=0, dtype="uint8")
    imp = np.maximum(imp, np.maximum(road.astype(np.float32), bld.astype(np.float32)))

    # ESA WorldCover 10 m: class 50 = built-up (buildings, roads, other man-made surfaces)
    wc_path = DATA / "worldcover.tif"
    if wc_path.exists():
        wc = np.zeros(shape_hi, dtype=np.uint8)
        with rasterio.open(wc_path) as wsrc:
            reproject(rasterio.band(wsrc, 1), wc, dst_transform=tr5, dst_crs=CRS,
                      resampling=Resampling.nearest)
        imp = np.maximum(imp, np.where(wc == 50, p.impervious_fraction_urban_landuse, 0.0).astype(np.float32))

    # --- aggregate to model resolution ------------------------------------
    z_g = _aggregate(dtm, f) if f > 1 else dtm[:ny, :nx]
    imp_c = _aggregate(imp, f) if f > 1 else imp[:ny, :nx]
    bld_c = (_aggregate(bld.astype(np.float32), f) if f > 1 else bld[:ny, :nx].astype(np.float32)) > 0.5
    z = z_g.copy()
    z[bld_c] += p.building_height

    n = np.where(imp_c > 0.5, p.n_impervious, p.n_pervious).astype(np.float32)
    road_c = None
    if osm_dir:
        # buildings are explicit walls now, so streets/open urban cells get their own n instead
        # of the 'effective' 0.08 that stood in for building blockage.
        road_c = (_aggregate(road.astype(np.float32), f) if f > 1 else road[:ny, :nx].astype(np.float32)) > 0.5
        n = np.where(imp_c > 0.5, p.osm_n_urban_open, p.n_pervious).astype(np.float32)
        n[road_c] = p.osm_n_road
    n[bld_c] = p.n_building

    infil = p.infiltration_pervious / 1000 / 3600
    sew = p.sewer_capacity_impervious / 1000 / 3600
    loss = ((1 - imp_c) * infil + imp_c * sew).astype(np.float32)
    loss[bld_c] = sew  # roofs drain to the sewer

    # --- Ravone alignment -> conduit chain --------------------------------
    chain_xy, is_culv = _chain_from_osm(z_g, tr, dx)
    culvert, corridor = _culvert_cells(chain_xy, is_culv, z.shape, tr, dx, p,
                                       corridor_buffer or p.corridor_buffer, bld_c)

    # --- active region: contributing catchment of the alignment + buffer ----
    # Seed = upstream portal only (the leading unlimited-intake entries); the urban
    # reach is covered by the buffer, since surface drainage on the plain is not
    # well defined by the DTM (sewers, kerbs, etc.).
    seed = np.zeros(z.shape, dtype=bool)
    n_portal = culvert["n_portal"]
    seed[culvert["cell_r"][:n_portal], culvert["cell_c"][:n_portal]] = True
    catch, _ = contributing_catchment(z_g, seed)
    alignment = np.zeros(z.shape, dtype=bool)
    alignment[culvert["cell_r"], culvert["cell_c"]] = True
    near = ndimage.distance_transform_edt(~alignment) * dx <= p.active_buffer
    active = (catch | near).astype(np.int32)

    # crop to the bounding box of the active region
    rr, cc = np.where(active > 0)
    pad = 3
    r0, r1 = max(rr.min() - pad, 0), min(rr.max() + pad + 1, z.shape[0])
    c0, c1 = max(cc.min() - pad, 0), min(cc.max() + pad + 1, z.shape[1])
    sl = (slice(r0, r1), slice(c0, c1))
    culvert = dict(cell_r=culvert["cell_r"] - r0, cell_c=culvert["cell_c"] - c0,
                   weir_w=culvert["weir_w"], cap=culvert["cap"],
                   n_portal=culvert["n_portal"])
    tr = tr * Affine.translation(c0, r0)
    catch_c = catch[sl]

    return Domain(z=z[sl].astype(np.float32), z_ground=z_g[sl].astype(np.float32),
                  manning=n[sl], loss_mps=loss[sl], imperv=imp_c[sl], building=bld_c[sl],
                  active=active[sl], corridor=corridor[sl] * active[sl], culvert=culvert,
                  transform=tr, dx=dx, chain_xy=chain_xy, chain_is_culvert=is_culv,
                  catchment=catch_c, road=(road_c[sl] if road_c is not None else None))


def _chain_from_osm(z_g, tr, dx):
    """Order OSM segments upstream->downstream by DTM elevation; return dense polyline."""
    segs = ravone_chain()
    inv = ~tr

    def elev(xy):
        c, r = inv * (xy[0], xy[1])
        r, c = int(r), int(c)
        r = np.clip(r, 0, z_g.shape[0] - 1)
        c = np.clip(c, 0, z_g.shape[1] - 1)
        return z_g[r, c]

    # OSM ways of one stream share end nodes: build the graph by coordinate equality
    # and walk it from the highest free end (the stream's source).
    key = lambda pt: (round(float(pt[0]), 1), round(float(pt[1]), 1))
    ends = {}
    for i, (pts, _) in enumerate(segs):
        ends.setdefault(key(pts[0]), []).append((i, 0))
        ends.setdefault(key(pts[-1]), []).append((i, 1))
    free = [k for k, v in ends.items() if len(v) == 1]
    start_key = max(free, key=lambda k: elev(np.array(k)))
    oriented, order, used = [], [], set()
    cur = start_key
    while True:
        nxt = [(i, e) for i, e in ends[cur] if i not in used]
        if not nxt:
            break
        i, e = nxt[0]
        used.add(i)
        pts, culv = segs[i]
        if e == 1:
            pts = pts[::-1]
        order.append(len(oriented))
        oriented.append((pts, culv))
        cur = key(pts[-1])
    if len(used) != len(segs):
        print(f"WARNING: stitched {len(used)}/{len(segs)} Ravone OSM segments")
    xy, flag = [], []
    for i in order:
        pts, culv = oriented[i]
        for a, b in zip(pts[:-1], pts[1:]):
            L = np.hypot(*(b - a))
            m = max(1, int(np.ceil(L / (dx / 2))))
            for k in range(m):
                xy.append(a + (b - a) * k / m)
                flag.append(culv)
    xy.append(oriented[order[-1]][0][-1])
    flag.append(oriented[order[-1]][1])
    xy, flag = np.array(xy), np.array(flag)
    # The conduit starts at the first (upstream-most) culvert portal; the open
    # hill channel above it carries water on the surface (resolved by the DEM).
    k0 = int(np.argmax(flag))
    return xy[k0:], flag[k0:]


def _capacity_profile(chain_xy, ent_r, ent_c, tr, p):
    """Capacity (m3/s) at each conduit entry: reach1 / mid / lower by position along the
    alignment.  Where the capacity drops, the surplus surcharges back onto the
    surface at that node (see solver.k_culvert)."""
    to_utm = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform
    seg = np.hypot(*np.diff(chain_xy, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)])

    def s_of(lonlat):
        x, y = to_utm(*lonlat)
        return s[int(np.argmin(np.hypot(chain_xy[:, 0] - x, chain_xy[:, 1] - y)))]

    s1, s2 = s_of(p.reach1_end_lonlat), s_of(p.sabotino_lonlat)
    inv = ~tr
    cols, rows = inv * (chain_xy[:, 0], chain_xy[:, 1])
    cell_to_s = {}
    for r, c, ss in zip(rows.astype(int), cols.astype(int), s):
        cell_to_s.setdefault((r, c), ss)
    cap = []
    for r, c in zip(ent_r, ent_c):
        ss = cell_to_s.get((r, c), 0.0)  # portal neighbours -> 0
        v = p.cap_reach1 if ss <= s1 else (p.cap_mid if ss < s2 else p.cap_lower)
        cap.append(v * p.cap_scale)
    cap = np.array(cap, np.float32)
    if p.backwater:  # flow at a node must also pass every node downstream of it
        cap = np.minimum.accumulate(cap[::-1])[::-1]
    return cap


def _culvert_cells(chain_xy, is_culv, shape, tr, dx, p, buffer_m, bld_c):
    inv = ~tr
    cols, rows = inv * (chain_xy[:, 0], chain_xy[:, 1])
    rows = rows.astype(int)
    cols = cols.astype(int)
    ok = (rows >= 0) & (rows < shape[0]) & (cols >= 0) & (cols < shape[1])
    rows, cols, flag = rows[ok], cols[ok], is_culv[ok]
    # unique consecutive cells
    ent_r, ent_c, ent_w = [], [], []
    seen = set()
    first = True
    n_portal = 1
    for r, c, fl in zip(rows, cols, flag):
        if (r, c) in seen:
            continue
        seen.add((r, c))
        if first:
            # upstream portal: all cells within portal_radius, unlimited intake
            k = int(np.ceil(p.portal_radius / dx))
            for dr in range(-k, k + 1):
                for dc in range(-k, k + 1):
                    rr, cc = r + dr, c + dc
                    if (dr * dr + dc * dc) * dx * dx > p.portal_radius ** 2:
                        continue
                    if 0 <= rr < shape[0] and 0 <= cc < shape[1] and (rr, cc) not in seen:
                        ent_r.append(rr); ent_c.append(cc); ent_w.append(-1.0)
                        seen.add((rr, cc))
            ent_r.append(r); ent_c.append(c); ent_w.append(-1.0)
            n_portal = len(ent_r)
            first = False
            continue
        # skip cells that are inside buildings (they never hold water)
        if bld_c[r, c]:
            continue
        # open reaches behave as the channel: unlimited intake; culvert reaches via inlets
        w = p.inlet_weir_width * dx / 5.0 if fl else -1.0
        ent_r.append(r); ent_c.append(c); ent_w.append(w)
    ent_cap = _capacity_profile(chain_xy, ent_r, ent_c, tr, p)
    culvert = dict(cell_r=np.array(ent_r, np.int32), cell_c=np.array(ent_c, np.int32),
                   weir_w=np.array(ent_w, np.float32), cap=ent_cap, n_portal=n_portal)
    mask = np.zeros(shape, dtype=bool)
    mask[rows, cols] = True
    dist = ndimage.distance_transform_edt(~mask) * dx
    corridor = (dist <= buffer_m).astype(np.int32)
    return culvert, corridor
