"""OPT-IN OSM variant of a design storm: buildings raised in the DEM + OSM roads/landuse for
imperviousness and Manning.  Same physics/parameters as run_scenario.py; only the terrain differs.
Results go to output/osm_<tag>/ (existing outputs are never touched).

Scenario B (October-2024-like):
  uv run python run_osm_scenario.py --intensity 23.7 --duration 180 --infil 2 --shape tri --tag osm_B
"""
import argparse
import json
import os

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import numpy as np

from ravone import plots
from ravone.config import OUT, Params
from ravone.scenarios import chicago_storm, constant_storm, run
from ravone.terrain import build


def save_npy_retry(path, arr, tries=8):
    import time
    for k in range(tries):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, arr)
            return
        except OSError:
            time.sleep(1.5 * (k + 1))
    raise RuntimeError(f"could not write {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intensity", type=float, required=True)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--infil", type=float, default=None)
    ap.add_argument("--dx", type=float, default=10.0)
    ap.add_argument("--tail", type=float, default=60.0)
    ap.add_argument("--shape", choices=["const", "tri"], default="const")
    ap.add_argument("--osm-dir", default="osm_extract", help="subfolder of data/ with *_osm.json")
    ap.add_argument("--tag", required=True, help="output folder name (must start with osm_)")
    a = ap.parse_args()
    assert a.tag.startswith("osm_"), "tag must start with osm_"

    p = Params(dx=a.dx)
    if a.infil is not None:
        p.infiltration_pervious = a.infil
    dom = build(p, buildings=True, osm_dir=a.osm_dir)
    print(f"domain {dom.z.shape}, building cells {int(dom.building.sum())}, road cells {int(dom.road.sum())}, "
          f"inlets {len(dom.culvert['cell_r'])}", flush=True)
    D = a.duration * 60
    rain = (constant_storm(a.intensity, D) if a.shape == "const"
            else chicago_storm(a.intensity * a.duration / 60, D))
    res = run(dom, p, rain, D + a.tail * 60, out_dt=300, cap_scale=1.0)

    out = OUT / a.tag
    out.mkdir(parents=True, exist_ok=True)
    total = a.intensity * a.duration / 60
    title = (f"[OSM-buildings variant] {a.intensity:g} mm/h x {a.duration:g} min ({total:.0f} mm), "
             f"{a.shape}, infiltration {p.infiltration_pervious:g} mm/h")
    plots.depth_map(dom, res["hmax_map"], "Max water depth - " + title, out / "max_depth_overview.png")
    plots.depth_map(dom, res["hmax_map"], "Max water depth, urban reach - " + title,
                    out / "max_depth_urban.png", zoom=plots.urban_zoom(dom), vmax=1.0, dpi=150)
    plots.timeseries(res, dom.culvert["cap"], title, out / "timeseries.png")
    save_npy_retry(out / "hmax.npy", res["hmax_map"])
    summ = dict(variant="OSM buildings + roads + landuse (opt-in)", osm_dir=a.osm_dir,
                intensity_mmh=a.intensity, duration_min=a.duration, total_mm=total, shape=a.shape,
                infiltration_mmh=p.infiltration_pervious,
                n_building_cells=int(dom.building.sum()), n_road_cells=int(dom.road.sum()),
                n_culvert_inlets=int(len(dom.culvert["cell_r"])),
                capacity_profile_m3s=[float(dom.culvert["cap"].max()), float(dom.culvert["cap"].min())],
                peak_Q_portal=float(res["Q_portal"].max()),
                peak_Q_outfall=float(res["Q_culvert"].max()),
                max_corridor_flooded_ha=float(res["corridor_flooded_m2"].max() / 1e4),
                max_flooded_ha=float(res["flooded_m2"].max() / 1e4),
                volumes={k: float(v) for k, v in res["volumes"].items()},
                wall_s=res["wall_s"])
    json.dump(summ, open(out / "summary.json", "w"), indent=2)
    print(json.dumps(summ, indent=2))


if __name__ == "__main__":
    main()
