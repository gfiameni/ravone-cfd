"""Aggregate scan results -> threshold table + figure.

For each (soil infiltration, storm duration) the peak discharge arriving at the culvert
is monotone in rain intensity.  We interpolate the intensity at which it reaches:
  * 8-10 m3/s : first limited spills observed by Arpae (and the urban minimum capacity)
  * 12-15 m3/s: overtopping of the open urban reaches
  * 22 m3/s   : capacity of the first culvert reach (portal)
and report the equivalent rainfall depth and (for 1 h / 3 h) the Bologna return period.
"""
import glob
import json
import os

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import numpy as np

from ravone import idf, plots
from ravone.config import OUT

LEVELS = [("first spills (10 m3/s)", 10.0), ("urban overtopping (14 m3/s)", 14.0),
          ("portal reach full (22 m3/s)", 22.0)]


def load():
    by = {}
    for fn in glob.glob(str(OUT / "scan_if*_d*" / "scan.json")):
        inf = float(fn.split("scan_if")[1].split("_d")[0])
        by.setdefault(inf, []).extend(json.load(open(fn)))
    return by


def cross(rows, D, level):
    rr = sorted([r for r in rows if r["duration_min"] == D], key=lambda r: r["intensity_mmh"])
    I = np.array([r["intensity_mmh"] for r in rr])
    Q = np.array([r["peak_Q"] for r in rr])
    if len(I) < 2 or Q.max() < level:
        return None
    if Q.min() >= level:
        return float(I[0])
    k = int(np.argmax(Q >= level))
    return float(np.interp(level, Q[k - 1:k + 1], I[k - 1:k + 1]))


def main():
    by = load()
    if not by:
        raise SystemExit("no scan results found")
    plots.threshold_plot(by, OUT / "thresholds.png")
    lines = ["| soil (infiltration) | storm | level | rain intensity | rain depth | approx. return period |",
             "|---|---|---|---|---|---|"]
    table = []
    for inf in sorted(by):
        for D in sorted({r["duration_min"] for r in by[inf]}):
            for name, lev in LEVELS:
                I = cross(by[inf], D, lev)
                if I is None:
                    continue
                depth = I * D / 60
                dh = D / 60
                T = ""
                if dh in idf.GUMBEL:
                    T = f"{idf.return_period(int(dh), depth):.1f} yr"
                lines.append(f"| {inf:g} mm/h | {D:g} min | {name} | {I:.0f} mm/h | {depth:.0f} mm | {T} |")
                table.append(dict(infiltration=inf, duration_min=D, level=name, intensity=I,
                                  depth_mm=depth, return_period=T))
    md = "\n".join(lines)
    (OUT / "thresholds.md").write_text(md + "\n")
    json.dump(table, open(OUT / "thresholds.json", "w"), indent=1)
    print(md)


if __name__ == "__main__":
    main()
