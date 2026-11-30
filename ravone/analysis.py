"""Post-processing helpers: where does the surplus water go (by culvert reach)?"""
import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from .config import CRS

ZONES = ["portal_reach1", "mid", "lower"]


def _s_along(chain_xy):
    seg = np.hypot(*np.diff(chain_xy, axis=0).T)
    return np.concatenate([[0], np.cumsum(seg)])


def reach_bounds(dom, p):
    """Along-alignment distances (m) of the reach1/mid and mid/lower transitions (same rule as terrain)."""
    to_utm = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform
    s = _s_along(dom.chain_xy)

    def s_of(ll):
        x, y = to_utm(*ll)
        return s[int(np.argmin(np.hypot(dom.chain_xy[:, 0] - x, dom.chain_xy[:, 1] - y)))]
    return s_of(p.reach1_end_lonlat), s_of(p.sabotino_lonlat), s


def flooded_by_zone(dom, p, hmax, thr=0.10):
    """Area (ha) with hmax > thr inside the corridor, split by the reach of the nearest alignment point;
    also the part outside the corridor (hillside / catchment)."""
    s1, s2, s = reach_bounds(dom, p)
    tree = cKDTree(dom.chain_xy)
    ny, nx = hmax.shape
    rr, cc = np.where(np.nan_to_num(hmax) > thr)
    tr = dom.transform
    xs, ys = tr * (cc + 0.5, rr + 0.5)
    _, idx = tree.query(np.c_[xs, ys])
    sc = s[idx]
    inc = dom.corridor[rr, cc] > 0
    a = dom.dx ** 2 / 1e4
    out = {
        "portal_reach1": float(((sc <= s1) & inc).sum() * a),
        "mid": float(((sc > s1) & (sc < s2) & inc).sum() * a),
        "lower": float(((sc >= s2) & inc).sum() * a),
        "outside_corridor": float((~inc).sum() * a),
        "corridor_union": float(inc.sum() * a),
        "total_union": float(len(rr) * a),
    }
    return out


def surcharge_by_reach(dom, surv):
    """Cumulative volume (m3) returned to the surface at each capacity drop, split by the reach that
    starts there.  surv: per-entry surcharge volume from the solver."""
    cap = np.asarray(dom.culvert["cap"], float)
    n = len(cap)
    n_portal = dom.culvert["n_portal"]
    # segments of constant capacity along the conduit
    cuts = [0] + [k for k in range(1, n) if cap[k] != cap[k - 1]] + [n]
    segs = [(cuts[i], cuts[i + 1], cap[cuts[i]]) for i in range(len(cuts) - 1)]
    res = {"by_segment": [dict(first_entry=int(a), n_entries=int(b - a), cap_m3s=float(c),
                               surcharge_m3=float(surv[a:b].sum())) for a, b, c in segs],
           "total_m3": float(np.sum(surv)), "n_portal_entries": int(n_portal)}
    return res
