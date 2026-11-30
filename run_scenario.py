"""Run one design storm and write maps + time series.

Examples
  uv run python run_scenario.py --intensity 60 --duration 60 --cap 25
  uv run python run_scenario.py --intensity 90 --duration 120 --cap 25 --dx 5
  uv run python run_scenario.py --intensity 23.7 --duration 180 --shape tri --infil 2 --cap-mid 18 --tag sens_B_capmid18
"""
import argparse
import json
import os
import time

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import numpy as np

from ravone import analysis, idf, plots
from ravone.config import OUT, Params
from ravone.scenarios import chicago_storm, constant_storm, run
from ravone.terrain import build


def _retry(fn, tries=8, delay=1.5):
    """OneDrive-safe: retry transient write failures."""
    last = None
    for k in range(tries):
        try:
            return fn()
        except OSError as ex:
            last = ex
            time.sleep(delay * (k + 1) ** 0.5)
    raise RuntimeError(f"write failed after {tries} attempts: {last}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intensity", type=float, required=True, help="mm/h (constant)")
    ap.add_argument("--duration", type=float, required=True, help="storm duration, minutes")
    ap.add_argument("--cap-scale", type=float, default=1.0, help="multiplier on the culvert capacity profile (22/14/10 m3/s)")
    ap.add_argument("--cap-reach1", type=float, default=None, help="m3/s, portal -> Via Saragozza (default Params.cap_reach1=22)")
    ap.add_argument("--cap-mid", type=float, default=None, help="m3/s, Via Saragozza -> Via Sabotino (default Params.cap_mid=14, ASSUMED)")
    ap.add_argument("--cap-lower", type=float, default=None, help="m3/s, Via Sabotino -> outfall (default Params.cap_lower=10)")
    ap.add_argument("--infil", type=float, default=None, help="pervious infiltration mm/h (saturated ~2, dry ~10)")
    ap.add_argument("--dx", type=float, default=10.0)
    ap.add_argument("--tail", type=float, default=60.0, help="minutes simulated after rain stops")
    ap.add_argument("--shape", choices=["const", "tri"], default="const")
    ap.add_argument("--backwater", action="store_true", help="surplus stays at the portal instead of resurfacing at reach transitions")
    ap.add_argument("--no-buildings", action="store_true")
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()

    p = Params(dx=a.dx)
    p.cap_scale = a.cap_scale
    p.backwater = a.backwater
    for k, v in (("cap_reach1", a.cap_reach1), ("cap_mid", a.cap_mid), ("cap_lower", a.cap_lower)):
        if v is not None:
            setattr(p, k, v)
    if a.infil is not None:
        p.infiltration_pervious = a.infil
    dom = build(p, buildings=not a.no_buildings)
    D = a.duration * 60
    rain = (constant_storm(a.intensity, D) if a.shape == "const"
            else chicago_storm(a.intensity * a.duration / 60, D))
    res = run(dom, p, rain, D + a.tail * 60, out_dt=300,
              cap_scale=1.0)  # capacity profile is already scaled inside build()

    tag = a.tag or f"{a.shape}_i{a.intensity:g}_d{a.duration:g}_if{p.infiltration_pervious:g}_cs{a.cap_scale:g}_dx{a.dx:g}" + ("_bw" if a.backwater else "")
    out = OUT / tag
    _retry(lambda: out.mkdir(parents=True, exist_ok=True))
    total = a.intensity * a.duration / 60
    dh = a.duration / 60
    T = idf.return_period(int(dh), total) if int(dh) in idf.GUMBEL and dh == int(dh) else None
    title = (f"{a.intensity:g} mm/h x {a.duration:g} min ({total:.0f} mm), "
             f"infiltration {p.infiltration_pervious:g} mm/h, capacity x{a.cap_scale:g}")
    if (p.cap_reach1, p.cap_mid, p.cap_lower) != (22.0, 14.0, 10.0):
        title += f" [{p.cap_reach1:g}/{p.cap_mid:g}/{p.cap_lower:g}]"
    # results first (so a failed plot never loses a finished simulation)
    _retry(lambda: np.save(out / "hmax.npy", res["hmax_map"]))
    summ = dict(intensity_mmh=a.intensity, duration_min=a.duration, total_mm=total,
                approx_return_period_yr=T, capacity_profile_m3s=[float(dom.culvert["cap"].max()), float(dom.culvert["cap"].min())],
                caps_reach1_mid_lower=[p.cap_reach1, p.cap_mid, p.cap_lower], cap_scale=p.cap_scale,
                backwater=p.backwater, dx=p.dx, infiltration_pervious=p.infiltration_pervious,
                peak_Q_portal=float(res["Q_portal"].max()),
                peak_Q_outfall=float(res["Q_culvert"].max()),
                max_corridor_flooded_ha=float(res["corridor_flooded_m2"].max() / 1e4),
                max_flooded_ha=float(res["flooded_m2"].max() / 1e4),
                volumes={k: float(v) for k, v in res["volumes"].items()},
                wall_s=res["wall_s"])
    try:
        summ["surcharge"] = analysis.surcharge_by_reach(dom, res["surcharge_by_entry_m3"])
        summ["flooded_union_ha_by_zone"] = analysis.flooded_by_zone(dom, p, res["hmax_map"])
    except Exception as ex:  # diagnostics must never kill a run
        summ["analysis_error"] = repr(ex)
    _retry(lambda: json.dump(summ, open(out / "summary.json", "w"), indent=2))
    _retry(lambda: np.save(out / "timeseries.npy", np.array([res["t"], res["Q_portal"], res["Q_culvert"],
                           res["corridor_flooded_m2"], res["flooded_m2"]])))
    for fn in (
        lambda: plots.depth_map(dom, res["hmax_map"], "Max water depth - " + title, out / "max_depth_overview.png"),
        lambda: plots.depth_map(dom, res["hmax_map"], "Max water depth, urban reach - " + title,
                                out / "max_depth_urban.png", zoom=plots.urban_zoom(dom), vmax=1.0, dpi=150),
        lambda: plots.timeseries(res, dom.culvert["cap"], title, out / "timeseries.png"),
    ):
        _retry(fn)
    print(json.dumps(summ, indent=2))


if __name__ == "__main__":
    main()
