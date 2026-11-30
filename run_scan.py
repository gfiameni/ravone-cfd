"""Scan rainfall intensity x duration to find when the Ravone culvert is overwhelmed.

Strategy: simulate each storm with an effectively unlimited conduit, recording the
discharge the conduit would have to carry (peak "demand" at the outfall).  For any
assumed capacity Qcap the overflow threshold is then the storm whose peak demand
equals Qcap (read from the curves).  Capacity-limited runs are used separately to
map where the surplus water goes (run_scenario.py).

  uv run python run_scan.py --durations 30 60 120 --intensities 10 20 30 45 60 80 100 130
"""
import argparse
import time
import json
import os

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import numpy as np

from ravone import idf
from ravone.config import OUT, Params
from ravone.scenarios import chicago_storm, constant_storm, run
from ravone.terrain import build


def save_json(obj, fn):
    """OneDrive-synced folders occasionally drop a directory or time out: retry."""
    import time
    for k in range(8):
        try:
            fn.parent.mkdir(parents=True, exist_ok=True)
            with open(fn, "w") as f:
                json.dump(obj, f, indent=1)
            return
        except OSError as ex:
            print("   write retry", k, ex, flush=True)
            time.sleep(3)
    raise RuntimeError(f"cannot write {fn}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--durations", type=float, nargs="+", default=[30, 60, 120])
    ap.add_argument("--intensities", type=float, nargs="+",
                    default=[10, 20, 30, 45, 60, 80, 100, 130])
    ap.add_argument("--dx", type=float, default=10.0)
    ap.add_argument("--tail", type=float, default=45.0)
    ap.add_argument("--out", default="scan")
    ap.add_argument("--shape", choices=["const", "tri"], default="const",
                    help="hyetograph: constant intensity, or triangular (same total, peak at 40%%)")
    ap.add_argument("--infil", type=float, default=None, help="pervious infiltration mm/h")
    a = ap.parse_args()

    p = Params(dx=a.dx)
    if a.infil is not None:
        p.infiltration_pervious = a.infil
    dom = build(p)
    out = OUT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    fn = out / "scan.json"
    for k in range(8):  # OneDrive can hand back stale handles right after a folder is recreated
        try:
            fn.parent.mkdir(parents=True, exist_ok=True)
            if fn.exists():
                rows = json.load(open(fn))
            break
        except OSError as ex:
            print("   read retry", k, ex, flush=True)
            time.sleep(3)
    done = {(r["duration_min"], r["intensity_mmh"]) for r in rows}
    for D in a.durations:
        for I in a.intensities:
            if (D, I) in done:
                continue
            fn_rain = (constant_storm(I, D * 60) if a.shape == 'const'
                       else chicago_storm(I * D / 60, D * 60))
            res = run(dom, p, fn_rain, (D + a.tail) * 60, cap_scale=1e6,
                      out_dt=300, verbose=False)
            tot = I * D / 60
            r = dict(duration_min=D, intensity_mmh=I, total_mm=tot,
                     peak_Q=float(res["Q_portal"].max()),
                     peak_Q_outfall=float(res["Q_culvert"].max()),
                     runoff_to_conduit_m3=float(res["volumes"]["culvert"]),
                     rain_m3=float(res["volumes"]["rain"]),
                     flooded_ha_unlimited=float(res["flooded_m2"].max() / 1e4),
                     corridor_ha_unlimited=float(res["corridor_flooded_m2"].max() / 1e4),
                     wall_s=res["wall_s"])
            rows.append(r)
            print(f"D={D:5.0f} min  I={I:5.0f} mm/h  total={tot:5.0f} mm  "
                  f"peakQ={r['peak_Q']:7.1f} m3/s  corridor={r['corridor_ha_unlimited']:5.1f} ha  "
                  f"[{r['wall_s']:.0f}s]", flush=True)
            save_json(rows, fn)


if __name__ == "__main__":
    main()
