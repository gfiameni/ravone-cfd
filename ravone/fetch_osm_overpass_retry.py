"""Time-boxed, resumable Overpass retry (small tiles, many mirrors, long backoff).

Writes only to data/osm_overpass/ (tile cache + merged JSON); never touches data/*.json or data/tiles.
    uv run python -m ravone.fetch_osm_overpass_retry [budget_minutes=20]
Everything that fails is logged (mirror, tile, HTTP status / error) in data/osm_overpass/failures.log.
"""
import json
import os
import sys
import time

import requests

from .config import BBOX_STUDY, DATA

UA = "ravone-cfd/0.2 (academic flood-model research; contact gfiameni@nvidia.com)"
MIRRORS = ["https://overpass-api.de/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter",
           "https://overpass.private.coffee/api/interpreter",
           "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
           "https://overpass.openstreetmap.ru/api/interpreter"]
OUT = DATA / "osm_overpass"

QUERIES = {  # name: (filter body, nx, ny)
    "landuse": ('way["landuse"]BB;way["natural"~"water|wood"]BB;way["leisure"~"park|pitch|garden"]BB;', 2, 8),
    "roads": ('way["highway"~"motorway|trunk|primary|secondary|tertiary|residential|unclassified|'
              'service|living_street"]BB;', 3, 12),
    "buildings": ('way["building"]BB;', 4, 24),
}


def log_fail(msg):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "failures.log", "a") as f:
        f.write(f"{time.strftime('%F %T')} {msg}\n")
    print("   ", msg, flush=True)


def post(query, mi):
    """one attempt on one mirror; returns elements or raises"""
    url = MIRRORS[mi % len(MIRRORS)]
    r = requests.post(url, data={"data": query}, headers={"User-Agent": UA, "Accept": "application/json"},
                      timeout=(15, 130))
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return r.json()["elements"]


def main(budget_min=20.0):
    t_end = time.time() + budget_min * 60
    w, s, e, n = BBOX_STUDY
    mi, backoff = 0, 20
    for name, (body, nx, ny) in QUERIES.items():
        cache = OUT / "tiles" / name
        cache.mkdir(parents=True, exist_ok=True)
        todo = [(i, j) for i in range(nx) for j in range(ny) if not (cache / f"{i}_{j}.json").exists()]
        print(f"== {name}: {len(todo)}/{nx * ny} tiles to fetch", flush=True)
        for i, j in todo:
            tw, te = w + (e - w) * i / nx, w + (e - w) * (i + 1) / nx
            ts, tn = s + (n - s) * j / ny, s + (n - s) * (j + 1) / ny
            q = f"[out:json][timeout:120];({body.replace('BB', f'({ts},{tw},{tn},{te})')});out geom tags;"
            tries = 0
            while time.time() < t_end:
                try:
                    els = post(q, mi)
                    (cache / f"{i}_{j}.json").write_text(json.dumps(els))
                    backoff = 20
                    print(f"  {name} tile {i},{j}: {len(els)} el via {MIRRORS[mi % len(MIRRORS)].split('/')[2]}",
                          flush=True)
                    break
                except Exception as ex:  # noqa: BLE001
                    log_fail(f"{name} tile {i},{j} {MIRRORS[mi % len(MIRRORS)].split('/')[2]}: {repr(ex)[:90]}")
                    mi += 1
                    tries += 1
                    if tries % len(MIRRORS) == 0:  # full round of mirrors failed -> long backoff
                        wait = min(backoff, max(0, t_end - time.time()))
                        print(f"  all mirrors failed, sleeping {wait:.0f}s", flush=True)
                        time.sleep(wait)
                        backoff = min(backoff * 2, 300)
            else:
                print("time budget exhausted", flush=True)
                break
        have = [(i, j) for i in range(nx) for j in range(ny) if (cache / f"{i}_{j}.json").exists()]
        print(f"== {name}: {len(have)}/{nx * ny} tiles cached", flush=True)
        if len(have) == nx * ny:
            seen = {}
            for i, j in have:
                for el in json.loads((cache / f"{i}_{j}.json").read_text()):
                    seen[el["id"]] = el
            (OUT / f"{name}_osm.json").write_text(json.dumps({"elements": list(seen.values())}))
            print(f"saved {OUT / (name + '_osm.json')} ({len(seen)} elements)", flush=True)
        if time.time() >= t_end:
            break


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 20.0)
