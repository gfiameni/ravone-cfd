"""City-entrance zoom maps from EXISTING outputs (no simulation is run).

For every output/<scenario>/ with hmax.npy + summary.json write
output/<scenario>/max_depth_city_entrance.png, then (if A/B/C at dx=10 exist) the side-by-side
output/city_entrance_comparison.png.  dx is parsed from the scenario name ("dx5" -> 5, else 10);
--backwater only changes the capacity profile, not the geometry, so Params defaults are used.

  uv run python make_city_maps.py [scenario ...]
"""
import json
import os
import re
import sys
import time

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import numpy as np

from ravone import plots
from ravone.config import OUT, Params
from ravone.terrain import build

COMPARE = ["A_saturated_36mm_3h", "B_oct2024like_71mm_3h", "C_dry_47mm_1h"]


def _retry(fn, tries=8, delay=1.5):
    last = None
    for k in range(tries):
        try:
            return fn()
        except (OSError, ValueError, EOFError) as ex:  # stale handle, partial .npy, ...
            last = ex
            time.sleep(delay * (k + 1) ** 0.5)
    raise RuntimeError(str(last))


def parse_dx(name):
    m = re.search(r"dx(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 10.0


def load(name):
    d = OUT / name
    try:
        hm = _retry(lambda: np.load(d / "hmax.npy"))
        summ = _retry(lambda: json.load(open(d / "summary.json")))
    except Exception as ex:
        print(f"skip {name}: {ex}")
        return None
    return hm, summ


def title_of(name, summ):
    s = f"{name}: {summ.get('intensity_mmh', float('nan')):g} mm/h x {summ.get('duration_min', float('nan')):g} min"
    s += f" ({summ.get('total_mm', float('nan')):.0f} mm), peak portal {summ.get('peak_Q_portal', float('nan')):.1f} m³/s"
    return s


def main():
    names = sys.argv[1:] or sorted(p.name for p in OUT.iterdir()
                                   if p.is_dir() and (p / "hmax.npy").exists() and (p / "summary.json").exists()) \
        if OUT.exists() else []
    doms, loaded = {}, {}
    for name in names:
        r = load(name)
        if r is None:
            continue
        hm, summ = r
        dx = parse_dx(name)
        if dx not in doms:
            print(f"building domain dx={dx:g} ...", flush=True)
            doms[dx] = build(Params(dx=dx))
        dom = doms[dx]
        if hm.shape != dom.z.shape:
            print(f"skip {name}: hmax shape {hm.shape} != domain {dom.z.shape}")
            continue
        loaded[name] = (hm, summ, dx)
        path = OUT / name / "max_depth_city_entrance.png"
        plots.city_entrance_map(dom, hm, "Max water depth, city entrance - " + title_of(name, summ), path)
        print("wrote", path, flush=True)

    # comparison A/B/C (dx=10)
    have = [n for n in COMPARE if n not in loaded and (OUT / n).exists()]
    for n in COMPARE:  # scenarios not in the requested list may still exist
        if n not in loaded and (OUT / n / "hmax.npy").exists() and (OUT / n / "summary.json").exists():
            r = load(n)
            if r is not None and 10.0 in doms and r[0].shape == doms[10.0].z.shape:
                loaded[n] = (*r, 10.0)
    del have
    avail = [n for n in COMPARE if n in loaded]
    if len(avail) >= 2:
        plots.city_entrance_comparison(doms[10.0], [loaded[n][0] for n in avail],
                                       [title_of(n, loaded[n][1]) .replace(": ", "\n", 1) for n in avail],
                                       OUT / "city_entrance_comparison.png")
        print("wrote", OUT / "city_entrance_comparison.png", "with", avail)
    else:
        print(f"comparison skipped: only {avail} of {COMPARE} available")
    missing = [n for n in COMPARE if n not in avail]
    if missing:
        print("not (yet) available:", missing)


if __name__ == "__main__":
    main()
