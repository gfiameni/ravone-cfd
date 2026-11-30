"""5 m city-entrance maps and 10 m vs 5 m comparison (read-only on simulation outputs).

For S in (B, A) where output/city5m_S/hmax.npy exists:
  output/city5m_S/max_depth_city_entrance_5m.png      detailed map (plots.city_entrance_map, dx = 5)
  output/city5m_S/compare_10m_vs_5m.png               side-by-side 10 m | 5 m on the same window/colour scale
  output/city5m_S/compare_10m_vs_5m.md / .json        flooded area and depths in the entrance window
  uv run python make_city5m.py
"""
import json
import os
import time
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ravone import plots
from ravone.config import OUT, Params
from ravone.terrain import build

REF10 = {"B": "B_oct2024like_71mm_3h", "A": "A_saturated_36mm_3h"}
NAME = {"B": "B: Oct-2024-like, 71 mm / 3 h triangular, saturated",
        "A": "A: 12 mm/h x 3 h (36 mm), saturated"}


def _retry(fn, tries=8, delay=1.5):
    last = None
    for k in range(tries):
        try:
            return fn()
        except (OSError, ValueError, EOFError) as ex:
            last = ex
            time.sleep(delay * (k + 1) ** 0.5)
    raise RuntimeError(str(last))


def window_stats(dom, h, zoom, portal_xy):
    t = dom.transform
    nr, nc = h.shape
    cc, rr = np.meshgrid(np.arange(nc), np.arange(nr))
    xs, ys = t * (cc + 0.5, rr + 0.5)
    h = np.nan_to_num(h)
    x0, x1, y0, y1 = zoom
    win = (xs > x0) & (xs < x1) & (ys > y0) & (ys < y1) & (dom.active > 0)
    a = dom.dx ** 2 / 1e4
    d_portal = np.hypot(xs - portal_xy[0], ys - portal_xy[1])
    out = {"dx": dom.dx,
           "window_area_gt10cm_ha": float((win & (h > 0.10)).sum() * a),
           "window_area_gt50cm_ha": float((win & (h > 0.50)).sum() * a),
           "window_area_gt100cm_ha": float((win & (h > 1.00)).sum() * a),
           "window_max_depth_m": float(h[win].max()),
           "window_p99_depth_wet_m": float(np.percentile(h[win & (h > 0.10)], 99)) if (win & (h > 0.10)).any() else 0.0}
    for r in (100, 250, 500):
        m = win & (d_portal <= r)
        out[f"max_depth_within_{r}m_of_portal_m"] = float(h[m].max()) if m.any() else 0.0
        out[f"area_gt10cm_within_{r}m_of_portal_ha"] = float((m & (h > 0.10)).sum() * a)
    return out


def doit(s, doms):
    d5 = OUT / f"city5m_{s}"
    if not (d5 / "hmax.npy").exists() or not (d5 / "summary.json").exists():
        print(f"city5m_{s}: not available yet")
        return
    h5 = _retry(lambda: np.load(d5 / "hmax.npy"))
    s5 = _retry(lambda: json.load(open(d5 / "summary.json")))
    h10 = _retry(lambda: np.load(OUT / REF10[s] / "hmax.npy"))
    s10 = _retry(lambda: json.load(open(OUT / REF10[s] / "summary.json")))
    for dx in (5.0, 10.0):
        if dx not in doms:
            print(f"building domain dx={dx:g}", flush=True)
            doms[dx] = build(Params(dx=dx))
    dom5, dom10 = doms[5.0], doms[10.0]
    assert h5.shape == dom5.z.shape and h10.shape == dom10.z.shape, (h5.shape, dom5.z.shape, h10.shape, dom10.z.shape)
    zoom = plots.city_entrance_zoom(dom10)
    px, py = dom10.chain_xy[plots._chain_index_near(dom10, plots.CITY_PORTAL_LONLAT)]

    title5 = (f"Max water depth, city entrance, dx = 5 m - {NAME[s]}\n"
              f"portal peak {s5['peak_Q_portal']:.1f} m³/s, corridor flooded {s5['max_corridor_flooded_ha']:.1f} ha")
    _retry(lambda: plots.city_entrance_map(dom5, h5, title5, d5 / "max_depth_city_entrance_5m.png", dpi=200))

    # side-by-side, same window and colour scale (each on its own grid)
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 9.2), squeeze=False)
    fig.subplots_adjust(left=0.05, right=0.91, wspace=0.05, top=0.90, bottom=0.06)
    im = None
    for k, (ax, dom, h, sm, lab) in enumerate(zip(axes[0], (dom10, dom5), (h10, h5), (s10, s5), ("dx = 10 m", "dx = 5 m"))):
        im = plots._draw_city_entrance(ax, dom, h, zoom, vmax=1.5, annotate=(k == 0),
                                       title=f"{lab}: corridor flooded {sm['max_corridor_flooded_ha']:.1f} ha")
        if k > 0:
            ax.set_yticklabels([])
    cax = fig.add_axes([0.925, 0.2, 0.012, 0.6])
    cb = fig.colorbar(im, cax=cax, extend="max")
    cb.set_label("maximum water depth (m)", fontsize=9)
    fig.suptitle(f"City entrance, 10 m vs 5 m grid - {NAME[s]}", fontsize=11)
    _retry(lambda: fig.savefig(d5 / "compare_10m_vs_5m.png", dpi=170))
    plt.close(fig)

    st10 = window_stats(dom10, h10, zoom, (px, py))
    st5 = window_stats(dom5, h5, zoom, (px, py))
    glob = {k: (s10[k], s5[k]) for k in ("peak_Q_portal", "peak_Q_outfall", "max_corridor_flooded_ha", "max_flooded_ha")}
    _retry(lambda: json.dump({"dx10": st10, "dx5": st5, "summary": glob}, open(d5 / "compare_10m_vs_5m.json", "w"), indent=2))
    L = [f"# City entrance, 10 m vs 5 m - scenario {NAME[s]}", "",
         "Window = portal -> just past Via Sabotino (same window for both grids). Depth = maximum over the run.", "",
         "| metric | dx = 10 m | dx = 5 m | change |", "|---|---|---|---|"]

    def line(lab, a, b, f="{:.2f}"):
        ch = f"{100*(b/a-1):+.1f} %" if a else "n/a"
        L.append(f"| {lab} | {f.format(a)} | {f.format(b)} | {ch} |")
    line("portal peak flow (m³/s)", *glob["peak_Q_portal"], f="{:.2f}")
    line("outfall peak flow (m³/s)", *glob["peak_Q_outfall"], f="{:.2f}")
    line("corridor flooded, max simultaneous (ha)", *glob["max_corridor_flooded_ha"], f="{:.1f}")
    line("total flooded, max simultaneous (ha)", *glob["max_flooded_ha"], f="{:.1f}")
    line("window: area > 10 cm, union (ha)", st10["window_area_gt10cm_ha"], st5["window_area_gt10cm_ha"], f="{:.1f}")
    line("window: area > 50 cm (ha)", st10["window_area_gt50cm_ha"], st5["window_area_gt50cm_ha"], f="{:.1f}")
    line("window: area > 100 cm (ha)", st10["window_area_gt100cm_ha"], st5["window_area_gt100cm_ha"], f="{:.1f}")
    line("window: max depth (m)", st10["window_max_depth_m"], st5["window_max_depth_m"])
    line("window: 99th pct depth of wet cells (m)", st10["window_p99_depth_wet_m"], st5["window_p99_depth_wet_m"])
    for r in (100, 250, 500):
        line(f"max depth within {r} m of portal (m)", st10[f"max_depth_within_{r}m_of_portal_m"], st5[f"max_depth_within_{r}m_of_portal_m"])
        line(f"area > 10 cm within {r} m of portal (ha)", st10[f"area_gt10cm_within_{r}m_of_portal_ha"], st5[f"area_gt10cm_within_{r}m_of_portal_ha"], f="{:.1f}")
    md = "\n".join(L) + "\n"
    _retry(lambda: (d5 / "compare_10m_vs_5m.md").write_text(md))
    print(md)


if __name__ == "__main__":
    doms = {}
    for s in ("B", "A"):
        doit(s, doms)
