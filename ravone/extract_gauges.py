"""Extract 5/15-min and hourly precipitation (B13011) of Arpae stations around Bologna for 18-21 Oct 2024
from the Arpae open-data monthly archive (data/obs/arpae_obs_2024-10.json.gz) -> data/obs/gauges_bologna_oct2024.csv"""
import csv
import gzip
import json
import sys

SRC = "data/obs/arpae_obs_2024-10.json.gz"
OUT = "data/obs/gauges_bologna_oct2024.csv"
LON = (11.15, 11.50)
LAT = (44.35, 44.62)
DAYS = ("2024-10-18", "2024-10-19", "2024-10-20", "2024-10-21")

n = 0
with gzip.open(SRC, "rt") as f, open(OUT, "w", newline="") as o:
    w = csv.writer(o)
    w.writerow(["station", "network", "lon", "lat", "time_utc", "accum_s", "precip_mm"])
    for line in f:
        # cheap prefilter before JSON parsing: lon/lat are integers in 1e-5 deg
        try:
            i = line.index('"lon": ')
            lon = int(line[i + 7:line.index(",", i)]) / 1e5
            j = line.index('"lat": ')
            lat = int(line[j + 7:line.index(",", j)]) / 1e5
        except ValueError:
            continue
        if not (LON[0] <= lon <= LON[1] and LAT[0] <= lat <= LAT[1]):
            continue
        k = line.index('"date": "')
        t = line[k + 9:k + 29]
        if t[:10] not in DAYS:
            continue
        r = json.loads(line)
        name = r["data"][0]["vars"].get("B01019", {}).get("v", "?")
        for blk in r["data"][1:]:
            tr = blk.get("timerange")
            v = blk["vars"].get("B13011", {}).get("v")
            if tr and tr[0] == 1 and v is not None:
                w.writerow([name, r.get("network"), lon, lat, t, tr[2], v])
                n += 1
print("rows", n)
