"""Time-resolved run for the 3D animation.

Same physics/parameters as run_osm_scenario.py (scenario B by default: October-2024-like, 71 mm in
3 h triangular hyetograph, saturated soil, OSM buildings), but advanced in chunks so that depth and
face discharge are recorded every --snap-dt seconds inside the city-entrance window only.

    uv run python run_anim_sim.py --dx 5 --tag anim_B
Writes output/<tag>/frames.npz (float16 h, qx, qy; t in s) + meta.json (grid transform of the crop).
"""
import argparse
import json
import os
import time

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import numpy as np

from ravone import plots
from ravone.config import OUT, Params
from ravone.scenarios import chicago_storm, constant_storm
from ravone.solver import Model
from ravone.terrain import build


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intensity", type=float, default=23.7)
    ap.add_argument("--duration", type=float, default=180.0)
    ap.add_argument("--infil", type=float, default=2.0)
    ap.add_argument("--dx", type=float, default=5.0)
    ap.add_argument("--tail", type=float, default=60.0)
    ap.add_argument("--shape", choices=["const", "tri"], default="tri")
    ap.add_argument("--osm-dir", default="osm_extract")
    ap.add_argument("--snap-dt", type=float, default=15.0)
    ap.add_argument("--pad", type=float, default=250.0, help="m around the city-entrance window")
    ap.add_argument("--pad-south", type=float, default=1000.0, help="extra metres of valley upstream of the portal")
    ap.add_argument("--window", type=float, nargs=4, default=None, metavar=("X0", "X1", "Y0", "Y1"),
                    help="crop window in projected coords (default: city-entrance zoom)")
    ap.add_argument("--rec-from", type=float, default=0.0, help="start recording frames at this time (min)")
    ap.add_argument("--tend", type=float, default=None, help="stop the run at this time (min)")
    ap.add_argument("--rain-src", choices=["synthetic", "gauge"], default="synthetic",
                    help="gauge = observed Paderno 15-min rain, 19 Oct 2024 (t=0 at --start UTC)")
    ap.add_argument("--start", default="2024-10-19 12:00")
    ap.add_argument("--tag", default="anim_B")
    a = ap.parse_args()

    p = Params(dx=a.dx)
    p.infiltration_pervious = a.infil
    dom = build(p, buildings=True, osm_dir=a.osm_dir)
    D = a.duration * 60
    T = D + a.tail * 60 if a.tend is None else a.tend * 60
    if a.rain_src == "gauge":
        from run_observed import observed_rain
        rain, _, _ = observed_rain("Paderno", a.start, "2024-10-20 02:00")
    else:
        rain = (constant_storm(a.intensity, D) if a.shape == "const"
                else chicago_storm(a.intensity * a.duration / 60, D))

    # crop window (projected coords -> array indices)
    x0, x1, y0, y1 = a.window if a.window else plots.city_entrance_zoom(dom, pad=a.pad)
    y0 -= a.pad_south
    tr = dom.transform
    nr, nc = dom.z.shape
    c0 = max(int((x0 - tr.c) / dom.dx), 0)
    c1 = min(int(np.ceil((x1 - tr.c) / dom.dx)), nc)
    r0 = max(int((tr.f - y1) / dom.dx), 0)
    r1 = min(int(np.ceil((tr.f - y0) / dom.dx)), nr)
    print(f"domain {dom.z.shape}; crop rows {r0}:{r1} cols {c0}:{c1} -> {(r1 - r0, c1 - c0)} cells", flush=True)

    m = Model(dom.z, dom.manning, dom.loss_mps, dom.active, dom.culvert, p,
              corridor=dom.corridor)
    ts, H, QX, QY, Qp, Qc = [], [], [], [], [], []
    wall0 = time.time()
    t = 0.0
    while t < T - 1e-9:
        t = min(t + a.snap_dt, T)
        res = m.run(t, rain, 1.0, out_dt=1e9, verbose=False)
        cs = m.cstate.numpy()
        if t < a.rec_from * 60 - 1e-9:
            if int(t / a.snap_dt) % 40 == 0:
                print(f"  (warm-up) t={t / 60:6.1f} min [{time.time() - wall0:.0f}s]", flush=True)
            continue
        ts.append(t)
        H.append(m.h.numpy()[r0:r1, c0:c1].astype(np.float16))
        Qc.append(float(cs[0]))
        Qp.append(float(cs[2]))
        if len(ts) % 20 == 0:
            print(f"  t={t / 60:6.1f} min  rain={rain(t):5.1f} mm/h  Qportal={Qp[-1]:6.2f}  Qculv={Qc[-1]:6.2f}  "
                  f"hmax(crop)={float(H[-1].max()):.2f} m  [{time.time() - wall0:.0f}s]", flush=True)

    out = OUT / a.tag
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "frames.npz", t=np.array(ts, np.float32), h=np.stack(H), Q_portal=np.array(Qp, np.float32), Q_culvert=np.array(Qc, np.float32),
                        rain=np.array([rain(x) for x in ts], np.float32))
    meta = dict(dx=dom.dx, origin_x=tr.c + c0 * dom.dx, origin_y=tr.f - r0 * dom.dx, rows=r1 - r0, cols=c1 - c0,
                crs="EPSG:7791", intensity_mmh=a.intensity, duration_min=a.duration, shape=a.shape,
                infiltration_mmh=a.infil, rain_src=a.rain_src, start_utc=a.start, snap_dt_s=a.snap_dt, osm_dir=a.osm_dir,
                chain_xy=dom.chain_xy.tolist(), chain_is_culvert=dom.chain_is_culvert.astype(int).tolist(),
                culvert_cap_m3s=[float(dom.culvert["cap"].max()), float(dom.culvert["cap"].min())])
    json.dump(meta, open(out / "meta.json", "w"))
    # ground / building rasters of the crop (for the 3D scene)
    np.savez_compressed(out / "terrain.npz", z_ground=dom.z_ground[r0:r1, c0:c1], z=dom.z[r0:r1, c0:c1],
                        building=dom.building[r0:r1, c0:c1], road=(dom.road[r0:r1, c0:c1] if dom.road is not None else
                                                              np.zeros((r1 - r0, c1 - c0), bool)),
                        imperv=dom.imperv[r0:r1, c0:c1])
    print(f"done: {len(ts)} frames in {time.time() - wall0:.0f}s -> {out}")


if __name__ == "__main__":
    main()
