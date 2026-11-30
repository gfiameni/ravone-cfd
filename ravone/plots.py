import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LightSource, Normalize


def _extent(dom):
    t = dom.transform
    nr, nc = dom.z.shape
    return (t.c, t.c + nc * dom.dx, t.f - nr * dom.dx, t.f)


def hillshade(dom):
    ls = LightSource(azdeg=315, altdeg=40)
    return ls.hillshade(dom.z_ground, vert_exag=2, dx=dom.dx, dy=dom.dx)


def urban_zoom(dom, pad=500.0, y_min=4927000.0):
    """Bounding box of the culverted urban reach (projected coords)."""
    xy = dom.chain_xy
    xy = xy[xy[:, 1] >= y_min]
    return (xy[:, 0].min() - pad, xy[:, 0].max() + pad, xy[:, 1].min() - pad, xy[:, 1].max() + pad)


def depth_map(dom, depth, title, path, vmax=1.5, zoom=None, dpi=130):
    """zoom=(xmin,xmax,ymin,ymax) in projected coords."""
    ext = _extent(dom)
    x0, x1, y0, y1 = zoom if zoom else ext
    w, h = x1 - x0, y1 - y0
    fig, ax = plt.subplots(figsize=(10, max(4, min(14, 10 * h / w))))
    ax.imshow(hillshade(dom), cmap="gray", extent=ext, vmin=0, vmax=1.2)
    bm = np.ma.masked_where(~dom.building, np.ones(dom.z.shape))
    ax.imshow(bm, extent=ext, cmap="gray_r", alpha=0.45, vmin=0, vmax=2)
    d = np.ma.masked_less(depth, 0.05)
    im = ax.imshow(d, extent=ext, cmap="turbo", norm=Normalize(0.05, vmax), alpha=0.9)
    x, y = dom.chain_xy[:, 0], dom.chain_xy[:, 1]
    ax.plot(x, y, "-", color="white", lw=3)
    ax.plot(x, y, "-", color="k", lw=1.4, label="Ravone culvert/channel alignment (OSM)")
    ax.set_title(title, fontsize=10)
    plt.colorbar(im, ax=ax, shrink=0.7, label="max water depth (m)", extend="max")
    ax.legend(loc="lower right", fontsize=8)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_xlabel("E (m, EPSG:7791)")
    ax.set_ylabel("N (m)")
    fig.tight_layout()
    fig.savefig(path, dpi=dpi)
    plt.close(fig)


def timeseries(res, cap, title, path):
    fig, ax = plt.subplots(3, 1, figsize=(9, 8), sharex=True)
    t = res["t"] / 60
    ax[0].bar(t, res["rain_mmh"], width=(t[1] - t[0]) * 0.9, color="steelblue")
    ax[0].set_ylabel("rain (mm/h)")
    ax[1].plot(t, res["Q_portal"], "k-", label="flow entering at portal")
    ax[1].plot(t, res["Q_culvert"], "g--", label="flow at outfall")
    ax[1].axhline(float(np.max(cap)), color="r", ls="--", label=f"portal reach capacity {np.max(cap):g} m³/s")
    ax[1].axhline(float(np.min(cap)), color="orange", ls=":", label=f"urban bottleneck {np.min(cap):g} m³/s")
    ax[1].set_ylabel("culvert flow (m³/s)")
    ax[1].legend(fontsize=8)
    ax[2].plot(t, res["corridor_flooded_m2"] / 1e4, "b-")
    ax[2].set_ylabel("flooded area >10 cm\nnear Ravone (ha)")
    ax[2].set_xlabel("time (min)")
    ax[0].set_title(title, fontsize=10)
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def threshold_plot(rows_by_infil, path, caps=(10.0, 22.0)):
    """rows_by_infil: {infil_mmh: [row,...]} rows from run_scan (duration, intensity, peak_Q)."""
    durs = sorted({r["duration_min"] for rs in rows_by_infil.values() for r in rs})
    fig, axes = plt.subplots(1, len(durs), figsize=(5 * len(durs), 4.6), sharey=True)
    axes = np.atleast_1d(axes)
    cols = plt.cm.viridis(np.linspace(0.1, 0.85, len(rows_by_infil)))
    for ax, D in zip(axes, durs):
        for col, (inf, rows) in zip(cols, sorted(rows_by_infil.items())):
            rr = sorted([r for r in rows if r["duration_min"] == D], key=lambda r: r["intensity_mmh"])
            if rr:
                ax.plot([r["intensity_mmh"] for r in rr], [r["peak_Q"] for r in rr], "o-", color=col,
                        label=f"infiltration {inf:g} mm/h")
        for c, ls in zip(caps, (":", "--")):
            ax.axhline(c, color="r", ls=ls, lw=1)
        ax.text(ax.get_xlim()[0], caps[0], " 10 m³/s: first spills / urban minimum", va="bottom",
                fontsize=7, color="r")
        ax.text(ax.get_xlim()[0], caps[1], " 22 m³/s: portal reach capacity", va="bottom",
                fontsize=7, color="r")
        ax.set_title(f"{D:g} min storm")
        ax.set_xlabel("rain intensity (mm/h)")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("peak inflow to culvert (m³/s)")
    axes[0].legend(fontsize=8)
    fig.suptitle("Ravone: peak discharge arriving at the culvert vs constant-intensity rainfall")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------------------
# City-entrance zoom (hill-foot portal -> Via Sabotino).  Added without touching
# the functions above.
# ---------------------------------------------------------------------------
CITY_PORTAL_LONLAT = (11.31474, 44.4801)    # first OSM culvert way starts here
CITY_END_LONLAT = (11.3228, 44.5015)        # downstream end of the zoom (just past Via Sabotino)


def save_figure_retry(fig, path, dpi=170, tries=8, delay=1.5, **kw):
    """savefig that survives transient OneDrive/NFS errors (stale handle, missing dir)."""
    import time
    from pathlib import Path

    path = Path(path)
    last = None
    for k in range(tries):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(path, dpi=dpi, **kw)
            return path
        except OSError as ex:  # incl. ESTALE
            last = ex
            time.sleep(delay * (k + 1) ** 0.5)
    raise RuntimeError(f"could not write {path} after {tries} attempts: {last}")


def _lonlat_to_xy(lon, lat):
    from pyproj import Transformer
    from ravone.config import CRS

    return Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform(lon, lat)


def _xy_to_lonlat(x, y):
    from pyproj import Transformer
    from ravone.config import CRS

    return Transformer.from_crs(CRS, "EPSG:4326", always_xy=True).transform(x, y)


def _chain_index_near(dom, lonlat):
    x, y = _lonlat_to_xy(*lonlat)
    return int(np.argmin(np.hypot(dom.chain_xy[:, 0] - x, dom.chain_xy[:, 1] - y)))


def city_entrance_zoom(dom, pad=300.0, min_aspect=0.62):
    """(xmin,xmax,ymin,ymax) window from the portal along the chain to ~Via Sabotino.
    Derived from the chain geometry; lon/lat anchors are converted with pyproj."""
    i1 = _chain_index_near(dom, CITY_END_LONLAT)
    i0 = _chain_index_near(dom, CITY_PORTAL_LONLAT)
    xy = dom.chain_xy[min(i0, i1):max(i0, i1) + 1]
    x0, x1 = xy[:, 0].min() - pad, xy[:, 0].max() + pad
    y0, y1 = xy[:, 1].min() - pad, xy[:, 1].max() + pad
    w, h = x1 - x0, y1 - y0
    if w < min_aspect * h:  # widen symmetrically so the figure is not a thin strip
        c = 0.5 * (x0 + x1)
        x0, x1 = c - 0.5 * min_aspect * h, c + 0.5 * min_aspect * h
    return x0, x1, y0, y1


def _city_roads(zoom):
    """Named roads inside the window, only if the OSM roads file exists in data/ (never invented)."""
    import json
    from ravone.config import DATA

    p = DATA / "roads_osm.json"
    if not p.exists():
        return []
    out = []
    x0, x1, y0, y1 = zoom
    for e in json.load(open(p))["elements"]:
        nm = e.get("tags", {}).get("name")
        hw = e.get("tags", {}).get("highway")
        if not nm or hw not in ("primary", "secondary", "tertiary") or not e.get("geometry"):
            continue
        pts = np.array([_lonlat_to_xy(g["lon"], g["lat"]) for g in e["geometry"]])
        inside = (pts[:, 0] > x0) & (pts[:, 0] < x1) & (pts[:, 1] > y0) & (pts[:, 1] < y1)
        if inside.sum() >= 3:
            out.append((nm, pts, inside))
    return out


def _nice_len(w):
    for v in (100, 200, 250, 500, 1000, 2000):
        if v >= w / 6:
            return v
    return 2000


def _draw_city_entrance(ax, dom, depth, zoom, vmax=1.5, title=None, annotate=True, params=None):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    from matplotlib.ticker import FixedLocator, FuncFormatter

    from ravone.config import Params

    p = params or Params()
    ext = _extent(dom)
    x0, x1, y0, y1 = zoom
    ax.imshow(hillshade(dom), cmap="gray", extent=ext, vmin=0, vmax=1.2, interpolation="bilinear")
    if dom.building.any():
        bm = np.ma.masked_where(~dom.building, np.ones(dom.z.shape))
        ax.imshow(bm, extent=ext, cmap="gray_r", alpha=0.45, vmin=0, vmax=2, interpolation="nearest")
    d = np.ma.masked_invalid(np.ma.masked_less(depth, 0.05))
    im = ax.imshow(d, extent=ext, cmap="turbo", norm=Normalize(0.05, vmax), alpha=0.85, interpolation="nearest")
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)

    # alignment: culvert segments dashed, open segments solid
    xy, cul = dom.chain_xy, np.asarray(dom.chain_is_culvert, bool)
    i0 = _chain_index_near(dom, CITY_PORTAL_LONLAT)
    i1 = min(len(xy) - 1, _chain_index_near(dom, CITY_END_LONLAT) + 60)
    seg_start = 0
    for k in range(1, len(xy) + 1):
        if k == len(xy) or cul[k] != cul[seg_start]:
            a, b = seg_start, min(k, len(xy) - 1)
            xs, ys = xy[a:b + 1, 0], xy[a:b + 1, 1]
            if cul[seg_start]:
                ax.plot(xs, ys, "-", color="white", lw=3.4, solid_capstyle="butt", zorder=4)
                ax.plot(xs, ys, linestyle=(0, (3, 2)), color="k", lw=1.6, zorder=5)
            else:
                ax.plot(xs, ys, "-", color="white", lw=3.4, zorder=4)
                ax.plot(xs, ys, "-", color="#d62728", lw=1.8, zorder=5)
            seg_start = k
    del i0, i1

    if annotate:
        pts = [
            ("Upstream culvert portal\n(hill foot, first OSM culvert way)", dom.chain_xy[_chain_index_near(dom, CITY_PORTAL_LONLAT)],
             "*", "white", "22 m³/s ->"),
            ("Reach 1 end: capacity 22 -> 14 m³/s", dom.chain_xy[_chain_index_near(dom, p.reach1_end_lonlat)], "D", "yellow", None),
            ("Via Sabotino reach: capacity 14 -> 10 m³/s", dom.chain_xy[_chain_index_near(dom, p.sabotino_lonlat)], "D", "orange", None),
        ]
        wdt = x1 - x0
        for k, (lab, (px, py), mk, mc, _) in enumerate(pts):
            ax.plot(px, py, mk, ms=13 if mk == "*" else 9, mfc=mc, mec="k", mew=1.3, zorder=7)
            # label on the side with more room, placed to the right of the marker
            right = (px - x0) < 0.5 * wdt
            dx_, ha = (0.06 * wdt, "left") if right else (-0.06 * wdt, "right")
            dy_ = (0.0, 0.0, 0.0)[k]
            ax.annotate(lab, (px, py), (px + dx_, py + dy_), fontsize=7.5, ha=ha, va="center", zorder=8,
                        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="k", lw=0.6, alpha=0.92),
                        arrowprops=dict(arrowstyle="-", color="k", lw=0.8))

    for nm, pts_, inside in _city_roads(zoom):  # empty with the data currently in the project
        j = np.where(inside)[0]
        m = j[len(j) // 2]
        ax.plot(pts_[inside, 0], pts_[inside, 1], "-", color="0.25", lw=0.6, alpha=0.7, zorder=3)
        ax.text(pts_[m, 0], pts_[m, 1], nm, fontsize=6, color="0.1", zorder=6,
                bbox=dict(fc="white", ec="none", alpha=0.6, pad=0.5))

    # scale bar (bottom-left) and north arrow (top-left)
    L = _nice_len(x1 - x0)
    sx, sy = x0 + 0.05 * (x1 - x0), y0 + 0.045 * (y1 - y0)
    ax.add_patch(Rectangle((sx - 0.015 * (x1 - x0), sy - 0.015 * (y1 - y0)), L + 0.03 * (x1 - x0),
                           0.045 * (y1 - y0), fc="white", ec="none", alpha=0.75, zorder=8))
    ax.plot([sx, sx + L], [sy, sy], "k-", lw=3, zorder=9, solid_capstyle="butt")
    ax.plot([sx, sx + L / 2], [sy, sy], "w-", lw=1.2, zorder=10, solid_capstyle="butt")
    ax.text(sx + L / 2, sy + 0.012 * (y1 - y0), f"{L:g} m", ha="center", va="bottom", fontsize=8, zorder=10)
    ax.annotate("", xy=(0.94, 0.95), xytext=(0.94, 0.86), xycoords="axes fraction", zorder=10,
                arrowprops=dict(arrowstyle="-|>", color="k", lw=2, mutation_scale=16))
    ax.text(0.94, 0.965, "N", transform=ax.transAxes, ha="center", va="bottom", fontsize=11, weight="bold", zorder=10)

    # axes labelled in lon/lat (ticks placed by projecting graticule values)
    xc, yc = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    lo0, la0 = _xy_to_lonlat(x0, y0)
    lo1, la1 = _xy_to_lonlat(x1, y1)
    lons = np.arange(np.ceil(lo0 * 200) / 200, lo1, 0.005)
    lats = np.arange(np.ceil(la0 * 200) / 200, la1, 0.005)
    xt = [_lonlat_to_xy(lo, _xy_to_lonlat(xc, yc)[1])[0] for lo in lons]
    yt = [_lonlat_to_xy(_xy_to_lonlat(xc, yc)[0], la)[1] for la in lats]
    ax.xaxis.set_major_locator(FixedLocator(xt))
    ax.yaxis.set_major_locator(FixedLocator(yt))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, i: f"{lons[i]:.3f}°E" if i < len(lons) else ""))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, i: f"{lats[i]:.3f}°N" if i < len(lats) else ""))
    ax.tick_params(labelsize=7)
    ax.grid(color="w", alpha=0.25, lw=0.5)

    # window statistics
    r0, c0 = (int((ext[3] - y1) // dom.dx), int((x0 - ext[0]) // dom.dx))
    r1, c1 = (int(np.ceil((ext[3] - y0) / dom.dx)), int(np.ceil((x1 - ext[0]) / dom.dx)))
    sub = np.nan_to_num(depth[max(r0, 0):r1, max(c0, 0):c1])
    ax.text(0.015, 0.985, f"in window: max depth {sub.max():.2f} m\narea > 0.10 m: {(sub > 0.10).sum() * dom.dx ** 2 / 1e4:.1f} ha",
            transform=ax.transAxes, ha="left", va="top", fontsize=7.5, zorder=10,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="0.4", lw=0.5, alpha=0.9))

    handles = [Line2D([], [], color="k", ls=(0, (3, 2)), lw=1.8, label="culvert (tunnel=culvert, OSM)"),
               Line2D([], [], color="#d62728", lw=2, label="open channel (OSM)")]
    ax.legend(handles=handles, loc="lower right", fontsize=7, framealpha=0.9, bbox_to_anchor=(1.0, 0.0))
    if title:
        ax.set_title(title, fontsize=9)
    return im


def city_entrance_map(dom, depth, title, path, vmax=1.5, dpi=180, zoom=None):
    """Zoomed map of where the Ravone enters Bologna: hill-foot portal -> Via Sabotino.
    hillshade + max-depth overlay (turbo 0.05..vmax m) + alignment (culvert dashed / open red),
    portal and reach-transition markers (22->14->10 m3/s), scale bar, north arrow."""
    zoom = zoom or city_entrance_zoom(dom)
    x0, x1, y0, y1 = zoom
    w, h = x1 - x0, y1 - y0
    fig, ax = plt.subplots(figsize=(8.5, max(6.0, min(13.0, 7.0 * h / w + 0.6))))
    im = _draw_city_entrance(ax, dom, depth, zoom, vmax=vmax, title=title)
    cb = fig.colorbar(im, ax=ax, shrink=0.75, pad=0.02, extend="max", ticks=np.linspace(0, vmax, 7)[1:])
    cb.set_label("maximum water depth (m)", fontsize=9)
    cb.ax.tick_params(labelsize=8)
    cb.ax.axhline(0.05, color="k", lw=0.5)
    fig.tight_layout()
    save_figure_retry(fig, path, dpi=dpi)
    plt.close(fig)


def city_entrance_comparison(dom, depths, titles, path, vmax=1.5, dpi=170, zoom=None):
    """Side-by-side city-entrance maps on one colour scale (depths: list of arrays)."""
    zoom = zoom or city_entrance_zoom(dom)
    x0, x1, y0, y1 = zoom
    w, h = x1 - x0, y1 - y0
    n = len(depths)
    pw = 5.0
    fig, axes = plt.subplots(1, n, figsize=(pw * n + 1.6, pw * h / w + 1.3), squeeze=False)
    fig.subplots_adjust(left=0.065, right=0.90, wspace=0.04, top=0.90, bottom=0.07)
    im = None
    for k, (ax, dpt, tt) in enumerate(zip(axes[0], depths, titles)):
        im = _draw_city_entrance(ax, dom, dpt, zoom, vmax=vmax, title=tt, annotate=(k == 0))
        if k > 0:
            ax.set_yticklabels([])
        if k > 0 and ax.get_legend() is not None:
            ax.get_legend().remove()
    pos = axes[0, -1].get_position()
    cax = fig.add_axes([0.92, pos.y0 + 0.12 * pos.height, 0.016, 0.76 * pos.height])
    cb = fig.colorbar(im, cax=cax, extend="max", ticks=np.linspace(0, vmax, 7)[1:])
    cb.set_label("maximum water depth (m)", fontsize=9)
    fig.suptitle("Ravone city entrance: hill-foot portal -> Via Sabotino (common colour scale)", fontsize=11)
    save_figure_retry(fig, path, dpi=dpi)
    plt.close(fig)
