"""Download open data: RER DTM 5 m (WCS), OSM buildings / landuse / Ravone."""
import json
import sys
import time

import numpy as np
import requests
from pyproj import Transformer

from .config import (BBOX_LONLAT, BBOX_STUDY, CRS, DATA, DTM_COVERAGE, DTM_WCS, OVERPASS,
                     USER_AGENT)

HDR = {"User-Agent": USER_AGENT, "Accept": "*/*"}


def bbox_utm():
    w, s, e, n = BBOX_LONLAT
    tr = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
    x0, y0 = tr.transform(w, s)
    x1, y1 = tr.transform(e, n)
    # snap to the 5 m grid (cell edges are multiples of 5 offset by 0)
    f = lambda v, up: (int(v // 5) + (1 if up else 0)) * 5
    return f(x0, False), f(y0, False), f(x1, True), f(y1, True)


def fetch_dtm(force=False):
    out = DATA / "dtm5.tif"
    if out.exists() and not force:
        print("DTM exists:", out)
        return out
    x0, y0, x1, y1 = bbox_utm()
    w, h = (x1 - x0) // 5, (y1 - y0) // 5
    print(f"DTM bbox {x0},{y0},{x1},{y1} -> {w}x{h} px")
    params = dict(service="WCS", version="1.0.0", request="GetCoverage",
                  coverage=DTM_COVERAGE, crs=CRS, bbox=f"{x0},{y0},{x1},{y1}",
                  width=w, height=h, format="GeoTIFF")
    r = requests.get(DTM_WCS, params=params, headers=HDR, timeout=300)
    r.raise_for_status()
    if r.content[:4] not in (b"II*\x00", b"MM\x00*"):
        raise RuntimeError("WCS did not return a GeoTIFF: " + r.text[:500])
    out.write_bytes(r.content)
    print("saved", out, len(r.content) / 1e6, "MB")
    return out


def fetch_worldcover(force=False):
    """ESA WorldCover 10 m (2021, v200), CC BY 4.0: windowed read of the COG tile."""
    import rasterio
    from rasterio.windows import from_bounds
    out = DATA / "worldcover.tif"
    if out.exists() and not force:
        print("exists:", out)
        return out
    w, s, e, n = BBOX_LONLAT
    url = ("/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
           "ESA_WorldCover_10m_2021_v200_N42E009_Map.tif")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="60"):
        with rasterio.open(url) as src:
            win = from_bounds(w, s, e, n, src.transform)
            win = win.round_offsets().round_lengths()
            a = src.read(1, window=win)
            prof = src.profile
            prof.update(width=a.shape[1], height=a.shape[0], transform=src.window_transform(win),
                        compress="deflate", tiled=False)
            prof.pop("blockxsize", None)
            prof.pop("blockysize", None)
    with rasterio.open(out, "w", **prof) as dst:
        dst.write(a, 1)
    print("saved", out, a.shape, "classes:", dict(zip(*np.unique(a, return_counts=True))))
    return out


MIRRORS = [OVERPASS, "https://overpass.kumi.systems/api/interpreter",
           "https://overpass.private.coffee/api/interpreter"]


def _post(query):
    last = None
    for attempt in range(2):
        for url in MIRRORS:
            try:
                r = requests.post(url, data={"data": query}, headers=HDR, timeout=(10, 90))
            except requests.RequestException as ex:
                last = repr(ex)[:80]
                print('   ', url.split('/')[2], 'error', last, flush=True)
                continue
            if r.status_code == 200:
                return r.json()["elements"]
            last = r.status_code
            print('   ', url.split('/')[2], 'HTTP', last, flush=True)
        time.sleep(8 * (attempt + 1))
    raise RuntimeError(f"Overpass failed: {last}")


def overpass_tiled(filter_body, name, nx=2, ny=8, force=False, bbox=None):
    """Run an Overpass query over a grid of tiles and merge (dedupe by id).
    Each tile is cached on disk so the download is resumable."""
    out = DATA / name
    if out.exists() and not force:
        print("exists:", out)
        return out
    w, s, e, n = bbox or BBOX_STUDY
    cache = DATA / "tiles" / name.replace(".json", "")
    cache.mkdir(parents=True, exist_ok=True)
    seen = {}
    for i in range(nx):
        for j in range(ny):
            tf = cache / f"{i}_{j}.json"
            if tf.exists():
                els = json.loads(tf.read_text())
            else:
                tw, te = w + (e - w) * i / nx, w + (e - w) * (i + 1) / nx
                ts, tn = s + (n - s) * j / ny, s + (n - s) * (j + 1) / ny
                bb = f"({ts},{tw},{tn},{te})"
                q = f"[out:json][timeout:120];({filter_body.replace('BB', bb)});out geom tags;"
                try:
                    els = _post(q)
                except RuntimeError as ex:
                    print(f"  tile {i},{j}: FAILED ({ex}); will retry on next run", flush=True)
                    continue
                tf.write_text(json.dumps(els))
            for el in els:
                seen[el["id"]] = el
            print(f"  tile {i},{j}: {len(els)} elements (total {len(seen)})", flush=True)
    missing = [(i, j) for i in range(nx) for j in range(ny) if not (cache / f"{i}_{j}.json").exists()]
    if missing:
        print(f"INCOMPLETE ({len(missing)} tiles missing): {name} not written; re-run to resume")
        return None
    out.write_text(json.dumps({"elements": list(seen.values())}))
    print("saved", out, out.stat().st_size / 1e6, "MB")
    return out


def fetch_osm():
    overpass_tiled('way["waterway"]["name"~"Ravone",i]BB;', "ravone_osm.json", 1, 1,
                   bbox=BBOX_LONLAT)
    overpass_tiled('way["landuse"]BB;way["natural"~"water|wood"]BB;'
                   'way["leisure"~"park|pitch|garden"]BB;', "landuse_osm.json", nx=2, ny=8)
    overpass_tiled('way["highway"~"motorway|trunk|primary|secondary|tertiary|'
                   'residential|unclassified|service|living_street"]BB;', "roads_osm.json",
                   nx=3, ny=12)
    overpass_tiled('way["building"]BB;', "buildings_osm.json", nx=4, ny=24)


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    fetch_dtm()
    fetch_worldcover()
    if "--osm" in sys.argv:
        fetch_osm()
