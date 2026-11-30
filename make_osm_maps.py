"""City-entrance map with OSM buildings + comparison of the opt-in OSM variant against the existing
WorldCover-only result (no simulation is run).  Writes into output/<osm_tag>/ only.

  uv run python make_osm_maps.py [--osm osm_B] [--base B_oct2024like_71mm_3h]
"""
import argparse
import dataclasses
import json
import os
import time

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PatchCollection
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Polygon as MplPoly

from ravone import plots
from ravone.config import OUT, Params
from ravone.terrain import _geom, _load_elements, _poly, build

THR = 0.10


def retry(fn, tries=8):
    last = None
    for k in range(tries):
        try:
            return fn()
        except (OSError, ValueError, EOFError) as ex:
            last = ex
            time.sleep(1.5 * (k + 1) ** 0.5)
    raise RuntimeError(str(last))


def write_retry(path, text, tries=8):
    for k in range(tries):
        try:
            path.write_text(text)
            return
        except OSError:
            time.sleep(1.5 * (k + 1))
    raise RuntimeError(path)


def window_mask(dom, zoom):
    ext = plots._extent(dom)
    x0, x1, y0, y1 = zoom
    m = np.zeros(dom.z.shape, bool)
    r0, c0 = max(int((ext[3] - y1) // dom.dx), 0), max(int((x0 - ext[0]) // dom.dx), 0)
    r1, c1 = int(np.ceil((ext[3] - y0) / dom.dx)), int(np.ceil((x1 - ext[0]) / dom.dx))
    m[r0:r1, c0:c1] = True
    return m


def stats(dom, h, mask=None):
    m = (dom.active > 0) if mask is None else mask & (dom.active > 0)
    hh = np.nan_to_num(h)
    cell = dom.dx ** 2 / 1e4
    return dict(flooded_ha=float((hh[m] > THR).sum() * cell), gt50cm_ha=float((hh[m] > 0.5).sum() * cell),
                gt100cm_ha=float((hh[m] > 1.0).sum() * cell), max_depth_m=float(hh[m].max()),
                mean_depth_flooded_m=float(hh[m][hh[m] > THR].mean()) if (hh[m] > THR).any() else 0.0)


def street_table(dom, hb, ho, zoom, min_len=150.0):
    """Sample max depth along named streets every 10 m; compare base vs OSM variant."""
    inv = ~dom.transform
    x0, x1, y0, y1 = zoom
    groups = {}
    for e in _load_elements("roads_osm.json", "osm_extract"):
        nm = e["tags"].get("name")
        if not nm or e["tags"].get("highway") not in ("primary", "secondary", "tertiary", "residential",
                                                       "unclassified", "living_street") \
                or e["tags"].get("tunnel") in ("yes", "culvert"):
            continue
        g = _geom(e)
        if g is None or g.length < 10:
            continue
        for d in np.arange(0, g.length, 10.0):
            pt = g.interpolate(d)
            if not (x0 < pt.x < x1 and y0 < pt.y < y1):
                continue
            c, r = inv * (pt.x, pt.y)
            r, c = int(r), int(c)
            if 0 <= r < dom.z.shape[0] and 0 <= c < dom.z.shape[1] and dom.active[r, c] > 0:
                groups.setdefault(nm, []).append((hb[r, c], ho[r, c]))
    rows = []
    for nm, v in groups.items():
        v = np.nan_to_num(np.array(v))
        L = len(v) * 10.0
        if L < min_len:
            continue
        rows.append(dict(street=nm, length_m=L,
                         wc_flooded_pct=float((v[:, 0] > THR).mean() * 100), osm_flooded_pct=float((v[:, 1] > THR).mean() * 100),
                         wc_mean_max_depth=float(v[:, 0].mean()), osm_mean_max_depth=float(v[:, 1].mean()),
                         wc_p90_depth=float(np.percentile(v[:, 0], 90)), osm_p90_depth=float(np.percentile(v[:, 1], 90))))
    rows.sort(key=lambda r: -(r["osm_flooded_pct"] / 100 * r["length_m"]))
    return rows


def draw_osm_layers(ax, zoom, label_streets=True):
    x0, x1, y0, y1 = zoom
    patches = []
    for e in _load_elements("buildings_osm.json", "osm_extract"):
        pg = _poly(e)
        if pg is None or not pg.bounds[0] < x1 or pg.bounds[2] < x0 or pg.bounds[1] > y1 or pg.bounds[3] < y0:
            continue
        patches.append(MplPoly(np.array(pg.exterior.coords), closed=True))
    ax.add_collection(PatchCollection(patches, fc="#3a3a3a", ec="none", alpha=0.85, zorder=3))
    if label_streets:
        seen = set()
        for e in _load_elements("roads_osm.json", "osm_extract"):
            nm, hw = e["tags"].get("name"), e["tags"].get("highway")
            if not nm or hw not in ("primary", "secondary", "tertiary") or nm in seen:
                continue
            g = _geom(e)
            if g is None:
                continue
            mid = g.interpolate(0.5, normalized=True)
            if x0 + 80 < mid.x < x1 - 80 and y0 + 80 < mid.y < y1 - 80 and g.length > 120:
                seen.add(nm)
                ax.text(mid.x, mid.y, nm, fontsize=5.5, color="k", zorder=9, ha="center",
                        bbox=dict(fc="white", ec="none", alpha=0.7, pad=0.4))
    return patches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--osm", default="osm_B")
    ap.add_argument("--base", default="B_oct2024like_71mm_3h")
    ap.add_argument("--osm-dir", default="osm_extract")
    a = ap.parse_args()
    outd = OUT / a.osm
    p = Params()
    d_osm = build(p, osm_dir=a.osm_dir)
    d_base = build(p)
    ho = retry(lambda: np.load(outd / "hmax.npy"))
    hb = retry(lambda: np.load(OUT / a.base / "hmax.npy"))
    so = retry(lambda: json.load(open(outd / "summary.json")))
    sb = retry(lambda: json.load(open(OUT / a.base / "summary.json")))
    assert ho.shape == hb.shape == d_osm.z.shape == d_base.z.shape, (ho.shape, hb.shape, d_osm.z.shape, d_base.z.shape)

    zoom = plots.city_entrance_zoom(d_osm)
    win = window_mask(d_osm, zoom)
    corr = d_osm.corridor > 0
    bld, road = d_osm.building, d_osm.road
    nob = ~bld
    res = {}
    for nm, h, d in (("worldcover_only", hb, d_base), ("osm_variant", ho, d_osm)):
        res[nm] = dict(domain=stats(d_osm, h), corridor=stats(d_osm, h, corr), city_window=stats(d_osm, h, win),
                       city_window_excl_building_cells=stats(d_osm, h, win & nob),
                       road_cells=stats(d_osm, h, road),
                       peak_Q_portal=(sb if nm == "worldcover_only" else so)["peak_Q_portal"],
                       max_corridor_flooded_ha_timeseries=(sb if nm == "worldcover_only" else so)["max_corridor_flooded_ha"],
                       max_flooded_ha_timeseries=(sb if nm == "worldcover_only" else so)["max_flooded_ha"],
                       volumes=(sb if nm == "worldcover_only" else so)["volumes"])
    fb, fo = np.nan_to_num(hb) > THR, np.nan_to_num(ho) > THR
    act = d_osm.active > 0
    res["overlap"] = dict(iou_flooded=float((fb & fo & act).sum() / max((fb | fo)[act].sum(), 1)),
                          flooded_both_ha=float((fb & fo & act).sum() * d_osm.dx ** 2 / 1e4),
                          flooded_only_wc_ha=float((fb & ~fo & act).sum() * d_osm.dx ** 2 / 1e4),
                          flooded_only_osm_ha=float((~fb & fo & act).sum() * d_osm.dx ** 2 / 1e4),
                          wc_flooded_ha_inside_osm_building_cells=float((fb & bld & act).sum() * d_osm.dx ** 2 / 1e4),
                          osm_flooded_cells_on_roads_pct=float((fo & road & act).sum() / max((fo & act).sum(), 1) * 100),
                          wc_flooded_cells_on_roads_pct=float((fb & road & act).sum() / max((fb & act).sum(), 1) * 100),
                          road_area_flooded_pct_osm=float((fo & road & act).sum() / max((road & act).sum(), 1) * 100),
                          road_area_flooded_pct_wc=float((fb & road & act).sum() / max((road & act).sum(), 1) * 100))
    res["urban_window_cells"] = dict(building_pct=float(bld[win & act].mean() * 100), road_pct=float(road[win & act].mean() * 100))
    streets = street_table(d_osm, hb, ho, zoom)
    res["streets"] = streets
    write_retry(outd / "comparison.json", json.dumps(res, indent=2))

    # ---- maps ------------------------------------------------------------------
    # 1) OSM variant, city entrance with building footprints and street names
    dom_draw = dataclasses.replace(d_osm, building=np.zeros_like(d_osm.building))
    x0, x1, y0, y1 = zoom
    w, h = x1 - x0, y1 - y0
    fig, ax = plt.subplots(figsize=(8.5, max(6.0, min(13.0, 7.0 * h / w + 0.6))))
    ttl = (f"[OSM-buildings variant] Max water depth, city entrance - scenario B (71 mm / 3 h triangular, infiltration 2 mm/h)\n"
           f"peak portal {so['peak_Q_portal']:.1f} m³/s; grey = OSM building footprints (raised 8 m in the DEM)")
    im = plots._draw_city_entrance(ax, dom_draw, ho, zoom, vmax=1.5, title=ttl)
    draw_osm_layers(ax, zoom)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    hnd, lab = ax.get_legend_handles_labels()
    ax.legend(handles=hnd + [Patch(fc="#3a3a3a", label="OSM buildings (Geofabrik extract)")], loc="lower right", fontsize=7,
              framealpha=0.9)
    cb = fig.colorbar(im, ax=ax, shrink=0.75, pad=0.02, extend="max", ticks=np.linspace(0, 1.5, 7)[1:])
    cb.set_label("maximum water depth (m)", fontsize=9)
    fig.tight_layout()
    plots.save_figure_retry(fig, outd / "max_depth_city_entrance.png", dpi=180)
    plt.close(fig)

    # 2) side-by-side: WorldCover-only | OSM variant | difference
    fig, axes = plt.subplots(1, 3, figsize=(17.5, 5.0 * h / w + 1.6))
    fig.subplots_adjust(left=0.05, right=0.93, wspace=0.05, top=0.88, bottom=0.07)
    w_, o_ = res["worldcover_only"]["city_window"], res["osm_variant"]["city_window"]
    im = plots._draw_city_entrance(axes[0], dom_draw, hb, zoom, vmax=1.5,
                                   title=f"WorldCover-only (existing, no buildings)\ncity window >0.10 m: {w_['flooded_ha']:.1f} ha")
    im = plots._draw_city_entrance(axes[1], dom_draw, ho, zoom, vmax=1.5, annotate=False,
                                   title=f"OSM variant (buildings + roads + landuse)\ncity window >0.10 m: {o_['flooded_ha']:.1f} ha")
    draw_osm_layers(axes[1], zoom, label_streets=False)
    for ax in axes[:2]:
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
    axes[1].set_yticklabels([])
    if axes[1].get_legend() is not None:
        axes[1].get_legend().remove()
    diff = np.nan_to_num(ho) - np.nan_to_num(hb)
    ax = axes[2]
    ext = plots._extent(d_osm)
    ax.imshow(plots.hillshade(d_osm), cmap="gray", extent=ext, vmin=0, vmax=1.2, interpolation="bilinear")
    dm = np.ma.masked_where(np.abs(diff) < 0.05, diff)
    imd = ax.imshow(dm, extent=ext, cmap="RdBu_r", norm=Normalize(-1, 1), alpha=0.9, interpolation="nearest")
    draw_osm_layers(ax, zoom)
    ax.plot(d_osm.chain_xy[:, 0], d_osm.chain_xy[:, 1], "k--", lw=1.2)
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
    ax.set_yticklabels([]); ax.set_xticklabels([])
    ax.set_title("difference in max depth (OSM variant - WorldCover-only)\nred = deeper with OSM, blue = shallower", fontsize=9)
    cax = fig.add_axes([0.945, 0.2, 0.012, 0.6])
    cbd = fig.colorbar(imd, cax=cax, extend="both")
    cbd.set_label("Δ max depth (m)", fontsize=9)
    fig.suptitle("Scenario B (71 mm / 3 h triangular, infiltration 2 mm/h), dx = 10 m: OSM buildings variant vs existing WorldCover-only result",
                 fontsize=11)
    plots.save_figure_retry(fig, outd / "comparison_vs_worldcover.png", dpi=150)
    plt.close(fig)

    # markdown summary
    r = res
    L = ["# Scenario B: OSM-buildings variant (opt-in) vs WorldCover-only", "",
         "| metric | WorldCover-only | OSM variant |", "|---|---|---|"]
    for lab_, key in (("flooded >0.10 m, whole active domain (ha)", ("domain", "flooded_ha")),
                      ("flooded >0.10 m, culvert corridor 300 m (ha)", ("corridor", "flooded_ha")),
                      ("flooded >0.10 m, city window (ha)", ("city_window", "flooded_ha")),
                      ("flooded >0.10 m, city window excl. OSM building cells (ha)", ("city_window_excl_building_cells", "flooded_ha")),
                      ("flooded >0.50 m, city window (ha)", ("city_window", "gt50cm_ha")),
                      ("flooded >1.00 m, city window (ha)", ("city_window", "gt100cm_ha")),
                      ("max depth, city window (m)", ("city_window", "max_depth_m")),
                      ("mean depth of flooded cells, city window (m)", ("city_window", "mean_depth_flooded_m")),
                      ("flooded >0.10 m on road cells (ha)", ("road_cells", "flooded_ha")),
                      ("mean depth of flooded road cells (m)", ("road_cells", "mean_depth_flooded_m"))):
        L.append(f"| {lab_} | {r['worldcover_only'][key[0]][key[1]]:.2f} | {r['osm_variant'][key[0]][key[1]]:.2f} |")
    for lab_, key in (("peak Q at portal (m³/s)", "peak_Q_portal"),
                      ("max corridor flooded, time series (ha)", "max_corridor_flooded_ha_timeseries")):
        L.append(f"| {lab_} | {r['worldcover_only'][key]:.2f} | {r['osm_variant'][key]:.2f} |")
    L += ["", f"Overlap of flooded cells (IoU): {r['overlap']['iou_flooded']:.2f}; both {r['overlap']['flooded_both_ha']:.1f} ha, "
              f"only WorldCover {r['overlap']['flooded_only_wc_ha']:.1f} ha, only OSM {r['overlap']['flooded_only_osm_ha']:.1f} ha; "
              f"WorldCover-only flooding inside OSM building cells {r['overlap']['wc_flooded_ha_inside_osm_building_cells']:.1f} ha.", "",
          f"Share of flooded cells that are road cells: WorldCover {r['overlap']['wc_flooded_cells_on_roads_pct']:.1f} % -> OSM "
          f"{r['overlap']['osm_flooded_cells_on_roads_pct']:.1f} %; share of road cells flooded: "
          f"{r['overlap']['road_area_flooded_pct_wc']:.1f} % -> {r['overlap']['road_area_flooded_pct_osm']:.1f} %.", "",
          "## Named streets in the city window (max depth sampled every 10 m)", "",
          "| street | length (m) | flooded % WC | flooded % OSM | mean max depth WC (m) | OSM (m) | p90 WC | p90 OSM |",
          "|---|---|---|---|---|---|---|---|"]
    for s in streets[:15]:
        L.append(f"| {s['street']} | {s['length_m']:.0f} | {s['wc_flooded_pct']:.0f} | {s['osm_flooded_pct']:.0f} | "
                 f"{s['wc_mean_max_depth']:.2f} | {s['osm_mean_max_depth']:.2f} | {s['wc_p90_depth']:.2f} | {s['osm_p90_depth']:.2f} |")
    write_retry(outd / "comparison.md", "\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
