"""Gauge-adjusted radar rainfall for the Ravone basin, 19-20 Oct 2024.

Arpae ZLR reflectivity (San Pietro Capofiume, 'itspc', 1 km, 5 min) -> Marshall-Palmer Z=200 R^1.6 (dBZ capped at 53)
-> hourly multiplicative bias adjustment against the Arpae gauges (data/obs/gauges_bologna_oct2024.csv) -> basin-mean
rain rate (pixels within 2 km of the Paderno gauge) written to data/obs/radar_rain_ravone.csv.

    uv run --with h5py python -m ravone.radar_rain
"""
import glob
import re
from datetime import datetime, timedelta

import h5py
import numpy as np
import pandas as pd
from pyproj import Transformer

RAD = "itspc"
START, END = datetime(2024, 10, 19, 12, 0), datetime(2024, 10, 20, 2, 0)
BASIN = "Paderno"


def load_frames():
    fr = {}
    for f in sorted(glob.glob(f"data/obs/radar/{RAD}_*.h5")):
        t = datetime.strptime(re.search(r"_(\d{14})", f).group(1), "%Y%m%d%H%M%S")
        if not START <= t <= END:
            continue
        h = h5py.File(f)
        a = h["dataset1/data1/data"][:].astype(float)
        w = h["dataset1/data1/what"].attrs
        dbz = np.where(a == w["nodata"], np.nan, np.where(a == w["undetect"], -99.0, a * w["gain"] + w["offset"]))
        proj = h["where"].attrs["projdef"].decode()
        fr[t] = dbz
    return fr, proj


def rate(dbz):
    z = 10 ** (np.clip(dbz, -99, 53) / 10)
    r = (z / 200.0) ** (1 / 1.6)
    r[dbz < 10] = 0.0                        # below ~0.1 mm/h
    return r                                 # mm/h


def main():
    fr, proj = load_frames()
    ts = sorted(fr)
    print(len(ts), "radar frames", ts[0], ts[-1])
    R = np.stack([rate(fr[t]) for t in ts])
    tf = Transformer.from_crs("EPSG:4326", proj.replace("+units=m", "+units=m"), always_xy=True)
    n = 256

    def pix(lon, lat):
        x, y = tf.transform(lon, lat)
        return int(round(y * -1 / 1000 + (n - 1) / 2)), int(round(x / 1000 + (n - 1) / 2))   # row, col

    g = pd.read_csv("data/obs/gauges_bologna_oct2024.csv")
    g["t"] = pd.to_datetime(g.time_utc).dt.tz_localize(None)
    st = g.drop_duplicates("station").set_index("station")[["lon", "lat"]]
    hour = g[g.accum_s == 3600].copy()
    hours = pd.date_range(START + timedelta(hours=1), END, freq="1h")
    tt = np.array([(t - ts[0]).total_seconds() for t in ts])
    rows = []
    for H in hours:
        sel = (np.array(ts) > H - timedelta(hours=1)) & (np.array(ts) <= H)
        if not sel.any():
            continue
        rad_h = R[sel].mean(axis=0)          # mm/h mean over the hour
        for s, (lon, lat) in st.iterrows():
            r, c = pix(lon, lat)
            if not (1 <= r < n - 1 and 1 <= c < n - 1):
                continue
            gv = hour[(hour.station == s) & (hour.t == H)].precip_mm
            if len(gv):
                rows.append((H, s, float(gv.iloc[0]), float(rad_h[r - 1:r + 2, c - 1:c + 2].mean())))
    d = pd.DataFrame(rows, columns=["H", "station", "gauge", "radar"])
    d.to_csv("data/obs/radar_vs_gauge_hourly.csv", index=False)
    ev = d.gauge.sum() / max(d.radar.sum(), 1e-6)
    print(f"event-wide gauge/radar ratio {ev:.2f}  (n={len(d)}); corr {np.corrcoef(d.gauge, d.radar)[0, 1]:.2f}")
    fac = {}
    for H, grp in d.groupby("H"):
        fac[H] = grp.gauge.sum() / grp.radar.sum() if grp.radar.sum() > 3 and grp.gauge.sum() > 3 else ev
    fac = pd.Series(fac).reindex(hours).fillna(ev).clip(0.25, 4.0)
    fac = fac.rolling(3, center=True, min_periods=1).mean()
    print(fac.round(2).to_string())

    r0, c0 = pix(*st.loc[BASIN])
    rr, cc = np.mgrid[r0 - 2:r0 + 3, c0 - 2:c0 + 3]
    m = (np.hypot(rr - r0, cc - c0) <= 2.0)
    basin = R[:, rr[m], cc[m]].mean(axis=1)
    out = pd.DataFrame({"t_utc": ts, "radar_raw_mmh": basin})
    out["factor"] = [fac.asof(t + timedelta(minutes=30)) if t + timedelta(minutes=30) >= fac.index[0] else ev for t in ts]
    out["factor"] = [float(fac.iloc[min(max(int(np.ceil((t - START).total_seconds() / 3600)) - 1, 0), len(fac) - 1)])
                     for t in ts]
    out["radar_adj_mmh"] = out.radar_raw_mmh * out.factor
    out.to_csv("data/obs/radar_rain_ravone.csv", index=False)
    dt = 5 / 60
    print(f"basin radar raw total {out.radar_raw_mmh.sum() * dt:.0f} mm, adjusted {out.radar_adj_mmh.sum() * dt:.0f} mm; "
          f"Paderno gauge {g[(g.station == BASIN) & (g.accum_s == 3600) & (g.t > START) & (g.t <= END)].precip_mm.sum():.0f} mm")


if __name__ == "__main__":
    main()
