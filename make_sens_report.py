"""Aggregate the cap_mid sensitivity runs: output/sens_cap_mid.md + output/sens_cap_mid.png.

Reads output/sens_{A,B,C}_capmid{10,14,18}/summary.json (written by run_sens.py).  Read-only on the runs.
  uv run python make_sens_report.py
"""
import json
import os
import time

os.environ.setdefault("MPLCONFIGDIR", ".mplcache")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ravone.config import OUT

SC = {"A": "A: 12 mm/h x 3 h (36 mm), infil 2", "B": "B: Oct-2024-like 71 mm tri, infil 2", "C": "C: 47 mm/h x 1 h, infil 10"}
CM = (10, 14, 18)
REF = {"A": "A_saturated_36mm_3h", "B": "B_oct2024like_71mm_3h", "C": "C_dry_47mm_1h"}


def _retry(fn, tries=8, delay=1.5):
    last = None
    for k in range(tries):
        try:
            return fn()
        except OSError as ex:
            last = ex
            time.sleep(delay * (k + 1) ** 0.5)
    raise RuntimeError(str(last))


def load():
    S = {}
    for s in SC:
        for cm in CM:
            f = OUT / f"sens_{s}_capmid{cm}" / "summary.json"
            if f.exists():
                S[(s, cm)] = _retry(lambda: json.load(open(f)))
    return S


def row(S, s, cm):
    d = S[(s, cm)]
    z = d["flooded_union_ha_by_zone"]
    sg = d["surcharge"]["by_segment"]
    # surcharge volumes at each capacity drop (segments after the first)
    drops = [(g["cap_m3s"], g["surcharge_m3"]) for g in sg[1:]]
    sur = sum(v for _, v in drops)
    return dict(peak_portal=d["peak_Q_portal"], peak_out=d["peak_Q_outfall"],
                corr=d["max_corridor_flooded_ha"], tot=d["max_flooded_ha"],
                z_p=z["portal_reach1"], z_m=z["mid"], z_l=z["lower"], z_out=z["outside_corridor"],
                z_corr=z["corridor_union"], sur=sur, drops=drops,
                mass=d["volumes"]["mass_error_m3"], rain=d["volumes"]["rain"], culv=d["volumes"]["culvert"])


def fmt_drops(drops):
    return "; ".join(f"-> {c:g}: {v/1e3:.1f}" for c, v in drops if v > 0) or "none"


def table(S):
    L = ["# Sensitivity to the assumed middle-reach culvert capacity (`cap_mid`)",
         "",
         "dx = 10 m, `cap_reach1` = 22 and `cap_lower` = 10 m³/s fixed; only `cap_mid` (Via Saragozza -> Via Sabotino) varies "
         "(default 14, an assumption). Scenarios as in `run_maps.py`. Not calibrated; indicative only.",
         "",
         "Columns: **corridor flooded** = max simultaneous area with depth > 10 cm within 300 m of the alignment (the metric in the README), "
         "**total flooded** = same over the whole active domain (incl. hillside ponding), "
         "**union by reach** = area exceeding 10 cm at any time inside the corridor, attributed to the reach of the nearest alignment point "
         "(portal->Saragozza / Saragozza->Sabotino / Sabotino->outfall). "
         "**Surcharge** = volume returned to the surface where the conduit capacity drops (thousand m³).",
         "",
         "| scen | cap_mid | portal peak (m³/s) | outfall peak (m³/s) | corridor flooded (ha) | total flooded (ha) | corridor union: portal-Saragozza / mid / lower (ha) | surcharge at capacity drops (10³ m³) | max mass err (m³) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for s in SC:
        for cm in CM:
            if (s, cm) not in S:
                continue
            r = row(S, s, cm)
            L.append(f"| {s} | {cm}{' (default)' if cm == 14 else ''} | {r['peak_portal']:.1f} | {r['peak_out']:.1f} | {r['corr']:.1f} | {r['tot']:.1f} | "
                     f"{r['z_p']:.1f} / {r['z_m']:.1f} / {r['z_l']:.1f} | {fmt_drops(r['drops'])} | {r['mass']:.1f} |")
    # deltas vs default
    L += ["", "## Change relative to the default (cap_mid = 14)", "",
          "| scen | cap_mid | Δ corridor flooded (ha, %) | Δ total flooded (ha, %) | Δ lower-reach union (ha) | Δ mid-reach union (ha) |", "|---|---|---|---|---|---|"]
    for s in SC:
        if (s, 14) not in S:
            continue
        b = row(S, s, 14)
        for cm in (10, 18):
            if (s, cm) not in S:
                continue
            r = row(S, s, cm)
            L.append(f"| {s} | {cm} | {r['corr']-b['corr']:+.1f} ({100*(r['corr']/b['corr']-1):+.1f} %) | "
                     f"{r['tot']-b['tot']:+.1f} ({100*(r['tot']/b['tot']-1):+.1f} %) | {r['z_l']-b['z_l']:+.1f} | {r['z_m']-b['z_m']:+.1f} |")
    # reproducibility vs existing outputs
    L += ["", "## Check: cap_mid = 14 vs the pre-existing runs in `output/`", "",
          "| scen | existing corridor / total (ha) | sens_*_capmid14 corridor / total (ha) | existing portal peak | new |", "|---|---|---|---|---|"]
    for s in SC:
        f = OUT / REF[s] / "summary.json"
        if f.exists() and (s, 14) in S:
            e = _retry(lambda: json.load(open(f)))
            n = S[(s, 14)]
            L.append(f"| {s} | {e['max_corridor_flooded_ha']:.2f} / {e['max_flooded_ha']:.2f} | {n['max_corridor_flooded_ha']:.2f} / {n['max_flooded_ha']:.2f} | "
                     f"{e['peak_Q_portal']:.2f} | {n['peak_Q_portal']:.2f} |")
    return "\n".join(L) + "\n"


def figure(S, path):
    fig, axs = plt.subplots(3, 3, figsize=(13, 11), sharex="col")
    col = {"p": "#1f77b4", "m": "#ff7f0e", "l": "#d62728"}
    for j, s in enumerate(SC):
        cms = [cm for cm in CM if (s, cm) in S]
        R = {cm: row(S, s, cm) for cm in cms}
        ax = axs[0, j]
        ax.plot(cms, [R[c]["corr"] for c in cms], "o-", color="k", label="corridor flooded (max, >10 cm)")
        ax.plot(cms, [R[c]["tot"] for c in cms], "s--", color="0.5", label="total flooded (domain)")
        ax.set_title(SC[s], fontsize=10)
        ax.set_ylabel("flooded area (ha)" if j == 0 else "")
        ax.set_ylim(bottom=0)
        ax.grid(alpha=0.3)
        for c in cms:
            ax.annotate(f"{R[c]['corr']:.1f}", (c, R[c]["corr"]), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=8)
        ax2 = ax.twinx()
        ax2.plot(cms, [R[c]["peak_portal"] for c in cms], "^:", color="#2ca02c", label="portal peak flow")
        ax2.set_ylim(0, 26)
        ax2.set_ylabel("portal peak (m³/s)" if j == 2 else "", color="#2ca02c")
        if j == 0:
            h1, l1 = ax.get_legend_handles_labels()
            h2, l2 = ax2.get_legend_handles_labels()
            ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="lower left")
        ax = axs[1, j]
        w = 2.5
        zp, zm, zl = (np.array([R[c][k] for c in cms]) for k in ("z_p", "z_m", "z_l"))
        ax.bar(cms, zp, w, color=col["p"], label="portal -> Saragozza")
        ax.bar(cms, zm, w, bottom=zp, color=col["m"], label="Saragozza -> Sabotino (mid)")
        ax.bar(cms, zl, w, bottom=zp + zm, color=col["l"], label="Sabotino -> outfall (lower)")
        ax.set_ylabel("corridor flooded, union (ha)" if j == 0 else "")
        ax.grid(alpha=0.3, axis="y")
        ax.set_ylim(top=ax.get_ylim()[1] * 1.35)
        if j == 0:
            ax.legend(fontsize=7, loc="upper left")
        ax = axs[2, j]
        # surcharge volumes at each capacity drop: label by drop target
        names = ["22 -> cap_mid (Saragozza)", "cap_mid -> 10 (Sabotino)"]
        v1 = []
        v2 = []
        for c in cms:
            d = S[(s, c)]["surcharge"]["by_segment"]
            if c == 10:      # one drop 22 -> 10 at Saragozza, none at Sabotino
                v1.append(d[1]["surcharge_m3"] / 1e3 if len(d) > 1 else 0.0); v2.append(0.0)
            else:
                v1.append(d[1]["surcharge_m3"] / 1e3); v2.append(d[2]["surcharge_m3"] / 1e3 if len(d) > 2 else 0.0)
        ax.bar(cms, v1, w, color="#9467bd", label="resurfaces at Via Saragozza (22 -> cap_mid)")
        ax.bar(cms, v2, w, bottom=v1, color="#8c564b", label="resurfaces at Via Sabotino (cap_mid -> 10)")
        ax.set_ylabel("surcharged volume (10³ m³)" if j == 0 else "")
        ax.set_xlabel("cap_mid (m³/s)")
        ax.set_xticks(CM)
        ax.grid(alpha=0.3, axis="y")
        ax.set_ylim(top=ax.get_ylim()[1] * 1.35)
        if j == 0:
            ax.legend(fontsize=7, loc="upper left")
    fig.suptitle("Sensitivity to the assumed middle-reach culvert capacity (22 / cap_mid / 10 m³/s, dx = 10 m)", fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    _retry(lambda: fig.savefig(path, dpi=150))
    plt.close(fig)


if __name__ == "__main__":
    S = load()
    print(f"loaded {len(S)} runs")
    md = table(S)
    _retry(lambda: (OUT / "sens_cap_mid.md").write_text(md))
    figure(S, OUT / "sens_cap_mid.png")
    print(md)
