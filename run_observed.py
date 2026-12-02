"""Simulate the 19-20 Oct 2024 event with the observed Paderno gauge rainfall and compare the simulated
flooded area with the regional flood perimeter (data/obs/, see data/obs/README.md).

    uv run python run_observed.py --dx 5 --infil 2 --tag obs_dx5_i2

Rain: Arpae gauge 'Paderno' (Ravone basin), 15-min accumulations (reference time = end of interval),
uniform over the catchment, t = 0 at --start (UTC).
"""
import argparse
import json
import os

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd
from rasterio import features
from shapely.geometry import box

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from ravone import plots
from ravone.config import CRS, OUT, Params
from ravone.scenarios import run
from ravone.terrain import build

GAUGES = "data/obs/gauges_bologna_oct2024.csv"
PERIM = "data/obs/flood_perimeter/Perimetrazione_Ottobre_2024_pl_v2_DSG_88_2025.gpkg"


def observed_rain(station, start, end, scale=1.0):
    d = pd.read_csv(GAUGES)
    d["t"] = pd.to_datetime(d.time_utc).dt.tz_localize(None)
    d = d[(d.station == station) & (d.accum_s == 900)].sort_values("t").drop_duplicates("t")
    t0 = pd.Timestamp(start)
    ends = ((d.t - t0).dt.total_seconds()).to_numpy()            # end of each 15-min interval, s
    mmh = d.precip_mm.to_numpy() * 4.0 * scale
    horizon = (pd.Timestamp(end) - t0).total_seconds()

    def f(t):
        i = np.searchsorted(ends, t, side="left")                # interval (end-900, end]
        return float(mmh[i]) if 0 <= i < len(ends) else 0.0
    return f, horizon, d.assign(mmh=mmh)


def radar_rain(start, end, scale=1.0, col="radar_adj_mmh"):
    """Basin-mean gauge-adjusted radar rain (ravone/radar_rain.py), linear interpolation in time."""
    d = pd.read_csv("data/obs/radar_rain_ravone.csv", parse_dates=["t_utc"])
    t0 = pd.Timestamp(start)
    x = (d.t_utc - t0).dt.total_seconds().to_numpy()
    y = d[col].to_numpy() * scale
    horizon = (pd.Timestamp(end) - t0).total_seconds()
    return (lambda t: float(np.interp(t, x, y, left=0.0, right=0.0))), horizon, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rain", choices=["gauge", "radar"], default="gauge")
    ap.add_argument("--cap-mid", type=float, default=None)
    ap.add_argument("--station", default="Paderno")
    ap.add_argument("--start", default="2024-10-19 12:00")
    ap.add_argument("--end", default="2024-10-20 02:00")
    ap.add_argument("--rain-scale", type=float, default=1.0)
    ap.add_argument("--no-fig", action="store_true")
    ap.add_argument("--infil", type=float, default=2.0)
    ap.add_argument("--dx", type=float, default=5.0)
    ap.add_argument("--osm-dir", default="osm_extract")
    ap.add_argument("--tag", default="obs_dx5_i2")
    a = ap.parse_args()

    p = Params(dx=a.dx)
    p.infiltration_pervious = a.infil
    if a.cap_mid is not None:
        p.cap_mid = a.cap_mid
    dom = build(p, buildings=True, osm_dir=a.osm_dir)
    rain, T, rd = (radar_rain(a.start, a.end, a.rain_scale) if a.rain == "radar"
                   else observed_rain(a.station, a.start, a.end, a.rain_scale))
    tot = sum(rain(t) for t in np.arange(150, T, 300)) / 12
    print(f"rain {a.station}: total {tot:.1f} mm over {T / 3600:.0f} h; domain {dom.z.shape}", flush=True)
    res = run(dom, p, rain, T, out_dt=300, cap_scale=1.0)
    out = OUT / a.tag
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "hmax.npy", res["hmax_map"])
    np.savez_compressed(out / "timeseries.npz", **{k: res[k] for k in ("t", "rain_mmh", "Q_portal", "Q_culvert",
                                                                       "corridor_flooded_m2", "flooded_m2", "hmax_m")})
    plots.timeseries(res, dom.culvert["cap"], f"{a.station} gauge rain, infil {a.infil:g} mm/h", out / "timeseries.png")

    # ---- compare with the observed flood perimeter ------------------------------------------------
    g = gpd.read_file(PERIM).to_crs(CRS)
    nr, nc = dom.z.shape
    tr = dom.transform
    x0, x1, y1, y0 = tr.c, tr.c + nc * dom.dx, tr.f, tr.f - nr * dom.dx
    g = g[g.intersects(box(x0, y0, x1, y1))]
    obs = features.rasterize(((geom, 1) for geom in g.geometry), out_shape=(nr, nc), transform=tr, fill=0,
                             dtype="uint8").astype(bool)
    # evaluation zone: urban reach window used for the animations (portal -> Via Sabotino + buffer)
    zx0, zx1, zy0, zy1 = plots.city_entrance_zoom(dom, pad=250.0)
    zone = np.zeros((nr, nc), bool)
    c0, c1 = int((zx0 - tr.c) / dom.dx), int(np.ceil((zx1 - tr.c) / dom.dx))
    r0, r1 = int((tr.f - zy1) / dom.dx), int(np.ceil((tr.f - zy0) / dom.dx))
    zone[max(r0, 0):r1, max(c0, 0):c1] = True
    land = zone & dom.active & ~dom.building      # perimeters are 'water on ground', not on roofs
    h = res["hmax_map"]
    summ = dict(rain=a.rain, cap_mid=p.cap_mid, station=a.station, rain_total_mm=tot, rain_scale=a.rain_scale, infiltration_mmh=a.infil, dx=dom.dx,
                peak_Q_portal=float(res["Q_portal"].max()), peak_Q_culvert=float(res["Q_culvert"].max()))
    for thr in (0.05, 0.10, 0.25):
        m = (h > thr) & land
        o = obs & land
        tp = (m & o).sum()
        summ[f"thr{thr:g}"] = dict(
            sim_ha=float(m.sum() * dom.dx ** 2 / 1e4), obs_ha=float(o.sum() * dom.dx ** 2 / 1e4),
            hit_rate=float(tp / max(o.sum(), 1)), precision=float(tp / max(m.sum(), 1)),
            csi=float(tp / max((m | o).sum(), 1)))
    json.dump(summ, open(out / "comparison.json", "w"), indent=2)
    print(json.dumps(summ, indent=2))

    if a.no_fig:
        return
    # ---- figure ---------------------------------------------------------------------------------------
    sl = (slice(max(r0, 0), r1), slice(max(c0, 0), c1))
    fig, ax = plt.subplots(1, 2, figsize=(13, 9), sharex=True, sharey=True)
    ext = [zx0, zx1, zy0, zy1]
    base = np.where(dom.building[sl], 0.35, 0.85)
    for k, a_ in enumerate(ax):
        a_.imshow(base, cmap="gray", vmin=0, vmax=1, extent=ext)
    ax[0].imshow(np.where(h[sl] > 0.05, h[sl], np.nan), cmap="Blues", vmin=0, vmax=1.5, extent=ext)
    ax[0].set_title(f"Simulated max depth (m), {a.station} rain {tot:.0f} mm, infil {a.infil:g} mm/h")
    ax[1].imshow(np.where(obs[sl], 1.0, np.nan), cmap="autumn", alpha=0.8, extent=ext)
    ax[1].imshow(np.where((h[sl] > 0.10), 1.0, np.nan), cmap="Blues", alpha=0.45, vmin=0, vmax=1, extent=ext)
    ax[1].set_title("Observed flood perimeter (orange) vs simulated >10 cm (blue)")
    fig.tight_layout()
    fig.savefig(out / "comparison.png", dpi=130)
    print("wrote", out)


if __name__ == "__main__":
    main()
