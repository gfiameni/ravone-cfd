"""3D animation of the Ravone flood entering the city (reads output/<tag>/ from run_anim_sim.py).

    uv run --with imageio-ffmpeg python render_anim_3d.py --tag anim_B            # full movie
    uv run python render_anim_3d.py --tag anim_B --test 90                        # single PNG at t=90 min

Terrain (buildings raised) is hillshaded; water is a translucent surface coloured by depth, drawn only
where depth > --hmin.  Camera looks uphill (from the city towards the hills) so the flood comes at you.
"""
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LightSource, LinearSegmentedColormap, Normalize

from ravone.config import OUT

S = {}  # per-process state
CROP = (40, 430, 20, 350)  # rows r0:r1, cols c0:c1 of the 5 m crop (valley mouth -> inner city)


def load(tag, step):
    d = OUT / tag
    f = np.load(d / "frames.npz")
    tr = np.load(d / "terrain.npz")
    meta = json.load(open(d / "meta.json"))
    z = tr["z"].astype(float)
    r0, r1, c0, c1 = CROP
    print("crop rows", r0, r1, "cols", c0, c1, flush=True)
    z = z[r0:r1, c0:c1]
    tr = {k: tr[k][r0:r1, c0:c1] for k in ("building", "road", "imperv")}
    S["crop"] = (r0, r1, c0, c1)
    sl = (slice(None, None, step), slice(None, None, step))
    S.update(t=f["t"], h=f["h"][:, r0:r1, c0:c1], qp=f["Q_portal"], qc=f["Q_culvert"], rain=f["rain"], meta=meta,
             z=z[sl], bld=tr["building"][sl], road=tr["road"][sl], imp=tr["imperv"][sl], step=step,
             cap=meta["culvert_cap_m3s"])
    dx = meta["dx"] * step
    ny, nx = S["z"].shape
    S["X"], S["Y"] = np.meshgrid(np.arange(nx) * dx, (ny - 1 - np.arange(ny)) * dx)  # y north-up
    ls = LightSource(azdeg=300, altdeg=40)
    zg = S["z"]
    shade = ls.hillshade(zg, vert_exag=1.5, dx=dx, dy=dx)
    base = np.zeros(zg.shape + (3,))
    base[:] = np.array([0.62, 0.66, 0.55])                                # grass / ground
    base[S["imp"] > 0.5] = np.array([0.70, 0.68, 0.64])                   # sealed surfaces
    base[S["road"]] = np.array([0.38, 0.38, 0.40])                        # roads
    base[S["bld"]] = np.array([0.80, 0.52, 0.42])                         # buildings
    rgb = base * (0.45 + 0.65 * shade[..., None])
    S["rgb"] = np.dstack([np.clip(rgb, 0, 1), np.ones(zg.shape)])
    # chain (river alignment) for a thin overlay
    S["chain"] = np.array(meta["chain_xy"])
    S["labels"] = street_labels(meta, S["h"], (r0, c0), step, S["z"].shape)
    S["cmap"] = LinearSegmentedColormap.from_list("w", ["#9fd8ff", "#2a8be8", "#0a3fa8", "#1b1464", "#7a0a5a"])


def street_labels(meta, H, off, step, shape, topn=22, hthr=0.3, minpts=10):
    """Named OSM streets that get flooded: one label per street at its deepest flooded point.
    Returns list of (name, x, y, row, col, depth_series)."""
    from pyproj import Transformer
    from shapely.geometry import LineString
    from ravone.config import CRS, DATA

    dx = meta["dx"]
    tf = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
    hmax = H.max(axis=0).astype(float)                      # in cropped full-res cells
    nr, nc = hmax.shape
    streets = {}
    for e in json.load(open(DATA / "osm_extract" / "roads_osm.json"))["elements"]:
        nm = e.get("tags", {}).get("name")
        if not nm or "geometry" not in e or len(e["geometry"]) < 2:
            continue
        xs, ys = tf.transform([g["lon"] for g in e["geometry"]], [g["lat"] for g in e["geometry"]])
        ln = LineString(np.c_[xs, ys])
        pts = np.array([ln.interpolate(d).coords[0] for d in np.arange(0, ln.length + dx, dx)])
        rr = ((meta["origin_y"] - pts[:, 1]) / dx - off[0]).astype(int)
        cc = ((pts[:, 0] - meta["origin_x"]) / dx - off[1]).astype(int)
        ok = (rr >= 0) & (rr < nr) & (cc >= 0) & (cc < nc)
        if ok.any():
            streets.setdefault(nm, []).append(np.c_[rr[ok], cc[ok]])
    out = []
    for nm, parts in streets.items():
        rc = np.vstack(parts)
        d = hmax[rc[:, 0], rc[:, 1]]
        fl = d > hthr
        if fl.sum() < minpts:
            continue
        k = int(np.argmax(np.where(fl, d, -1)))
        # label at the median of flooded points (readable position), snapped to the street
        idx = np.where(fl)[0]
        mid = idx[np.argsort(rc[idx, 0] * 1.0)[len(idx) // 2]]
        r, c = rc[mid]
        ser = H[:, max(r - 2, 0):r + 3, max(c - 2, 0):c + 3].reshape(len(H), -1).max(axis=1).astype(float)
        out.append(dict(name=nm, row=r // step, col=c // step, n=int(fl.sum()), hmax=float(d.max()), ser=ser))
    out.sort(key=lambda o: -o["n"])
    out = out[:topn]
    print("street labels:", [(o["name"], o["n"]) for o in out], flush=True)
    return out


def draw(i, path, zex=2.0):
    elev, azim = S["elev"], S["azim"]
    step = S["step"]
    h = S["h"][i].astype(float)[::step, ::step]
    z = S["z"]
    wet = h > S["hmin"]
    wz = np.where(wet, z + h + 0.15, np.nan)
    col = S["cmap"](Normalize(0, 3.0)(np.where(wet, h, 0)))
    col[..., 3] = np.where(wet, 0.88, 0)
    X, Y = S["X"], S["Y"]
    fig = plt.figure(figsize=(12.8, 7.2), dpi=S["dpi"])
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], projection="3d", computed_zorder=False)
    ax.plot_surface(X, Y, z, facecolors=S["rgb"], rstride=1, cstride=1, shade=False, linewidth=0,
                    antialiased=False, zorder=1)
    if wet.any():
        ax.plot_surface(X, Y, wz, facecolors=col, rstride=1, cstride=1, shade=False, linewidth=0,
                        antialiased=False, zorder=2)
    import matplotlib.patheffects as pe
    from mpl_toolkits.mplot3d import proj3d
    ax.set_box_aspect((X.max(), Y.max(), (z.max() - z.min()) * zex), zoom=S["zoom"])
    ax.view_init(elev=elev, azim=azim)
    M = ax.get_proj()
    cu, cv, _ = proj3d.proj_transform(np.array([0, X.max(), 0, X.max()]), np.array([0, 0, Y.max(), Y.max()]),
                                      np.full(4, z.mean()), M)
    su, sv = np.ptp(cu), np.ptp(cv)        # projected scene extent -> declutter thresholds
    placed = []
    for L in S["labels"]:            # sorted by importance
        if L["ser"][i] <= 0.15:
            continue
        r, c = L["row"], L["col"]
        if r >= z.shape[0] or c >= z.shape[1]:
            continue
        u, v, _ = proj3d.proj_transform(X[r, c], Y[r, c], z[r, c] + 14, M)
        if any(abs(u - pu) < 0.17 * su and abs(v - pv) < 0.035 * sv for pu, pv in placed):
            continue
        placed.append((u, v))
        ax.text(X[r, c], Y[r, c], z[r, c] + 14, L["name"], fontsize=9, weight="bold", color="#111",
                ha="center", va="bottom", zorder=10,
                path_effects=[pe.withStroke(linewidth=2.6, foreground="white")])
        ax.plot([X[r, c]] * 2, [Y[r, c]] * 2, [z[r, c], z[r, c] + 14], color="#111", lw=0.8, zorder=10)
    # rain streaks: count follows the observed intensity, new random positions every frame (flicker = falling)
    rmm = float(S["rain"][i])
    if S["rainfx"] and rmm > 0.5:
        rng = np.random.default_rng(1000 + i)
        n = int(min((rmm / 35.0) ** 0.5, 1.2) * S["nrain"])
        ny, nx = z.shape
        rr, cc = rng.integers(0, ny, n), rng.integers(0, nx, n)
        zs = z[rr, cc] + rng.uniform(4, 90, n)
        x0, y0 = X[rr, cc], Y[rr, cc]
        ln, sl = 14.0, 3.5                                   # streak length (m, vertical) and wind slant (m)
        segs = np.stack([np.c_[x0, y0, zs], np.c_[x0 + sl, y0 - sl * 0.3, zs - ln]], axis=1)
        from mpl_toolkits.mplot3d.art3d import Line3DCollection
        ax.add_collection3d(Line3DCollection(segs, colors=(0.20, 0.32, 0.55, 0.75), linewidths=1.1, zorder=20))
    ext = max(X.max(), Y.max())
    ax.set_box_aspect((X.max(), Y.max(), (z.max() - z.min()) * zex), zoom=S["zoom"])
    ax.set_zlim(z.min(), z.max())
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    t = S["t"][i]
    fig.text(0.02, 0.94,  "Torrente Ravone, Bologna: water entering the city", fontsize=17, weight="bold")
    m = S["meta"]
    if m.get("start_utc"):
        import pandas as pd
        loc = pd.Timestamp(m["start_utc"]) + pd.Timedelta(hours=2, seconds=float(t))   # CEST = UTC+2
        fig.text(0.02, 0.895, f"Observed Paderno-gauge rain, 19-20 Oct 2024 (saturated soil);  {loc:%a %d %b %H:%M} (CEST)   "
                 f"max depth {h.max():4.1f} m   rain {S['rain'][i]:4.0f} mm/h", fontsize=11, color="0.25")
    else:
        fig.text(0.02, 0.895, f"Oct-2024-like storm (triangular, 71 mm / 3 h), saturated soil;  t = {t / 60:5.1f} min   "
                 f"max depth {h.max():4.1f} m", fontsize=11, color="0.25")
    # hydrograph
    ah = fig.add_axes([0.06, 0.09, 0.30, 0.15], zorder=10)
    ah.patch.set_alpha(0.85)
    tm = S["t"] / 60
    ah.plot(tm, S["qp"], color="#1f77b4", label="inflow at portal")
    ah.plot(tm, S["qc"], color="#d62728", label="culvert discharge")
    ah.axhline(S["cap"][1], color="0.5", ls=":", lw=1)
    ah.text(S["tlim"][1] - 1, S["cap"][1] - 3.2, "urban culvert capacity ~10 m3/s", fontsize=7, color="0.4", ha="right")
    ah.axvline(t / 60, color="k", lw=1.2)
    ah.set_xlim(S["tlim"]); ah.set_ylim(0, 26)
    ah.set_ylabel("m3/s", fontsize=8); ah.set_xlabel("minutes", fontsize=8)
    ah.tick_params(labelsize=7); ah.legend(fontsize=7, loc="upper left", frameon=False)
    ar = ah.twinx(); ar.set_zorder(11)
    ar.fill_between(tm, 0, S["rain"], color="#aaaaaa", alpha=0.35, step="mid")
    ar.set_ylim(0, 100); ar.invert_yaxis(); ar.set_ylabel("rain mm/h", fontsize=8); ar.tick_params(labelsize=7)
    # depth legend
    cb = fig.add_axes([0.70, 0.07, 0.25, 0.018])
    cb.imshow(np.linspace(0, 1, 256)[None], cmap=S["cmap"], aspect="auto", extent=[0, 3, 0, 1])
    cb.set_yticks([]); cb.set_xticks([0, 1, 2, 3]); cb.set_xticklabels(["0", "1", "2", ">3 m"], fontsize=7)
    fig.text(0.70, 0.10, "flood depth", fontsize=8)
    fig.text(0.02, 0.012, "Model: local-inertial SWE, " + f"{S['meta']['dx']:g} m grid (5 m LiDAR DTM) + OSM buildings. Uncalibrated; culvert capacity per reach assumed.",
             fontsize=6, color="0.4")
    fig.savefig(path)
    plt.close(fig)


def work(args):
    global CROP
    tag, step, hmin, dpi, tlim, idxs, outdir, zoom, crop, elev, azim, rainfx, nrain = args
    if "h" not in S:
        CROP = crop
        load(tag, step)
        S.update(hmin=hmin, dpi=dpi, tlim=tlim, zoom=zoom, elev=elev, azim=azim, rainfx=rainfx, nrain=nrain)
    for k, i in idxs:
        draw(i, f"{outdir}/f{k:05d}.png")
    return len(idxs)


def main():
    global CROP
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="anim_B")
    ap.add_argument("--step", type=int, default=1, help="grid subsampling for rendering")
    ap.add_argument("--hmin", type=float, default=0.05)
    ap.add_argument("--t0", type=float, default=36.0)
    ap.add_argument("--t1", type=float, default=135.0)
    ap.add_argument("--every", type=int, default=1, help="use every n-th stored frame")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--crop", type=int, nargs=4, default=list(CROP), metavar=("R0", "R1", "C0", "C1"))
    ap.add_argument("--elev", type=float, default=30)
    ap.add_argument("--azim", type=float, default=70)
    ap.add_argument("--name", default="")
    ap.add_argument("--rain-fx", action="store_true", help="draw falling rain streaks (off by default)")
    ap.add_argument("--nrain", type=int, default=2600)
    ap.add_argument("--zoom", type=float, default=1.6)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--test", type=float, default=None, help="render one PNG at this time (min)")
    a = ap.parse_args()

    CROP = tuple(a.crop)
    load(a.tag, a.step)
    S.update(hmin=a.hmin, dpi=a.dpi, tlim=(a.t0, a.t1), zoom=a.zoom, elev=a.elev, azim=a.azim, rainfx=a.rain_fx, nrain=a.nrain)
    tmin = S["t"] / 60
    outdir = OUT / a.tag / f"frames3d{a.name}"
    outdir.mkdir(exist_ok=True)
    if a.test is not None:
        i = int(np.argmin(abs(tmin - a.test)))
        draw(i, str(OUT / a.tag / f"test{a.name}.png"))
        print("wrote", OUT / a.tag / f"test{a.name}.png")
        return
    sel = [i for i in range(len(tmin)) if a.t0 <= tmin[i] <= a.t1][::a.every]
    items = list(enumerate(sel))
    chunks = [items[k::a.workers * 4] for k in range(a.workers * 4)]
    with ProcessPoolExecutor(a.workers) as ex:
        done = 0
        for n in ex.map(work, [(a.tag, a.step, a.hmin, a.dpi, (a.t0, a.t1), c, str(outdir), a.zoom, tuple(a.crop), a.elev, a.azim, a.rain_fx, a.nrain) for c in chunks]):
            done += n
            print(f"  {done}/{len(items)} frames", flush=True)
    import imageio_ffmpeg
    mp4 = OUT / a.tag / f"ravone_flood_3d_{a.tag}{a.name}.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-framerate", str(a.fps), "-i", f"{outdir}/f%05d.png",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(mp4)], check=True)
    print("wrote", mp4)


if __name__ == "__main__":
    main()
