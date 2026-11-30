"""Rainfall scenarios and single-run driver."""
from dataclasses import replace

import numpy as np

from .config import Params
from .solver import Model
from .terrain import Domain, build


def constant_storm(intensity_mmh, duration_s):
    """Rectangular hyetograph."""
    return lambda t: intensity_mmh if t < duration_s else 0.0


def chicago_storm(total_mm, duration_s, peak_pos=0.4, a=0.0, c=0.0, b=0.0):
    """Simple triangular hyetograph with the same total depth."""
    peak_t = peak_pos * duration_s
    imax = 2.0 * total_mm / (duration_s / 3600.0)  # mm/h so that area = total

    def f(t):
        if t < 0 or t >= duration_s:
            return 0.0
        return imax * (t / peak_t if t < peak_t else (duration_s - t) / (duration_s - peak_t))
    return f


def run(dom: Domain, params: Params, rain_fn, t_end, cap_scale=1.0, out_dt=300.0,
        verbose=True, snapshots=(), device=None):
    corridor = dom.corridor
    m = Model(dom.z, dom.manning, dom.loss_mps, dom.active, dom.culvert, params,
              corridor=corridor, device=device)
    return m.run(t_end, rain_fn, cap_scale, out_dt=out_dt, verbose=verbose, snapshots=snapshots)
