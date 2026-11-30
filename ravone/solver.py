"""2D local-inertial shallow-water solver (de Almeida & Bates 2012) in NVIDIA Warp.

Rain-on-grid, wetting/drying, Manning friction, per-cell losses and a lumped
1D culvert ("conduit") with finite capacity that drains surface water from the
cells along the Ravone alignment.  Runs on CPU or CUDA.

Grid convention: arrays are [row, col] with row 0 = north (as in GeoTIFF).
 - qx[r, c] : unit discharge (m^2/s) across the EAST face of cell (r, c), +east
 - qy[r, c] : unit discharge across the SOUTH face of cell (r, c), +south
"""
import time

import numpy as np
import warp as wp

from .config import ROOT

wp.config.quiet = True
wp.config.kernel_cache_dir = str(ROOT / ".warp_cache")
G = 9.81


@wp.kernel
def k_flux_x(h: wp.array2d(dtype=wp.float32), z: wp.array2d(dtype=wp.float32),
             n: wp.array2d(dtype=wp.float32), qx: wp.array2d(dtype=wp.float32),
             dt: float, dx: float, theta: float, h_dry: float):
    r, c = wp.tid()
    nc = h.shape[1]
    if c >= nc - 1:
        return
    ha = h[r, c]
    hb = h[r, c + 1]
    za = z[r, c]
    zb = z[r, c + 1]
    ea = za + ha
    eb = zb + hb
    hf = wp.max(ea, eb) - wp.max(za, zb)
    if hf <= h_dry:
        qx[r, c] = 0.0
        return
    q = qx[r, c]
    ql = 0.0
    qr = 0.0
    if c > 0:
        ql = qx[r, c - 1]
    if c < nc - 2:
        qr = qx[r, c + 1]
    nf = 0.5 * (n[r, c] + n[r, c + 1])
    qm = theta * q + 0.5 * (1.0 - theta) * (ql + qr)
    num = qm - 9.81 * hf * dt * (eb - ea) / dx
    den = 1.0 + 9.81 * dt * nf * nf * wp.abs(q) / wp.pow(hf, 7.0 / 3.0)
    qn = num / den
    # Flux limiter: never remove more than a quarter of the donor cell's water
    # (each cell has four faces) and never exceed Froude ~ 1 (stability on steep
    # hillslopes in very shallow flow).
    qlim_f = hf * wp.sqrt(9.81 * hf)
    qn = wp.clamp(qn, -qlim_f, qlim_f)
    if qn > 0.0:
        qn = wp.min(qn, 0.25 * ha * dx / dt)
    else:
        qn = wp.max(qn, -0.25 * hb * dx / dt)
    qx[r, c] = qn


@wp.kernel
def k_flux_y(h: wp.array2d(dtype=wp.float32), z: wp.array2d(dtype=wp.float32),
             n: wp.array2d(dtype=wp.float32), qy: wp.array2d(dtype=wp.float32),
             dt: float, dx: float, theta: float, h_dry: float):
    r, c = wp.tid()
    nr = h.shape[0]
    if r >= nr - 1:
        return
    ha = h[r, c]
    hb = h[r + 1, c]  # south neighbour
    za = z[r, c]
    zb = z[r + 1, c]
    ea = za + ha
    eb = zb + hb
    hf = wp.max(ea, eb) - wp.max(za, zb)
    if hf <= h_dry:
        qy[r, c] = 0.0
        return
    q = qy[r, c]
    ql = 0.0
    qr = 0.0
    if r > 0:
        ql = qy[r - 1, c]
    if r < nr - 2:
        qr = qy[r + 1, c]
    nf = 0.5 * (n[r, c] + n[r + 1, c])
    qm = theta * q + 0.5 * (1.0 - theta) * (ql + qr)
    num = qm - 9.81 * hf * dt * (eb - ea) / dx  # +south
    den = 1.0 + 9.81 * dt * nf * nf * wp.abs(q) / wp.pow(hf, 7.0 / 3.0)
    qn = num / den
    qlim_f = hf * wp.sqrt(9.81 * hf)
    qn = wp.clamp(qn, -qlim_f, qlim_f)
    if qn > 0.0:
        qn = wp.min(qn, 0.25 * ha * dx / dt)
    else:
        qn = wp.max(qn, -0.25 * hb * dx / dt)
    qy[r, c] = qn


@wp.kernel
def k_depth(h: wp.array2d(dtype=wp.float32), qx: wp.array2d(dtype=wp.float32),
            qy: wp.array2d(dtype=wp.float32), loss: wp.array2d(dtype=wp.float32),
            active: wp.array2d(dtype=wp.int32), hmax: wp.array2d(dtype=wp.float32),
            acc: wp.array(dtype=wp.float64),  # [rain, loss, boundary]
            dt: float, dx: float, rain: float):
    r, c = wp.tid()
    nr = h.shape[0]
    nc = h.shape[1]
    qe = qx[r, c]
    qw = 0.0
    if c > 0:
        qw = qx[r, c - 1]
    qs = qy[r, c]
    qn = 0.0
    if r > 0:
        qn = qy[r - 1, c]
    hn = h[r, c] + dt * (qw - qe + qn - qs) / dx
    hn = wp.max(hn, 0.0)
    a = float(active[r, c])
    # rain
    rin = rain * dt * a
    hn = hn + rin
    # losses (infiltration / minor sewer drainage), limited by available water
    ls = wp.min(loss[r, c] * dt, hn)
    hn = hn - ls
    cell_area = dx * dx
    wp.atomic_add(acc, 0, wp.float64(rin * cell_area))
    wp.atomic_add(acc, 1, wp.float64(ls * cell_area))
    # open boundary: domain edge and cells outside the active region are free outfalls
    if a < 0.5 or r == 0 or c == 0 or r == nr - 1 or c == nc - 1:
        wp.atomic_add(acc, 2, wp.float64(hn * cell_area))
        hn = 0.0
    h[r, c] = hn
    if hn > hmax[r, c]:
        hmax[r, c] = hn


@wp.kernel
def k_culvert(h: wp.array2d(dtype=wp.float32), cell_r: wp.array(dtype=wp.int32),
              cell_c: wp.array(dtype=wp.int32), weir_w: wp.array(dtype=wp.float32),
              cap: wp.array(dtype=wp.float32), capmul: float, cw: float, dt: float, dx: float,
              state: wp.array(dtype=wp.float32),   # [Q_total, n_saturated_portals]
              vol: wp.array(dtype=wp.float64), nent: int, n_portal: int,
              surv: wp.array(dtype=wp.float64)):  # surv[k]: cumulative volume surcharged at entry k (diagnostic only)
    """Sequential scan along the conduit, upstream -> downstream.

    Entries are ordered by position along the alignment.  Each entry offers
    intake from its surface cell (weir law, or unlimited when weir_w<0).
    In-conduit discharge is capped by the (reach-wise) capacity `cap[k]`; when the
    capacity drops downstream, the surplus is returned to the surface at that node.
    """
    tid = wp.tid()
    if tid != 0:
        return
    Q = float(0.0)
    Qp = float(0.0)
    sat = float(0.0)
    area = dx * dx
    for k in range(nent):
        r = cell_r[k]
        c = cell_c[k]
        capk = cap[k] * capmul
        if k == n_portal:  # flow carried after the portal cluster (recorded before any early exit)
            Qp = Q
        # conduit narrows: the surplus surcharges back onto the street here
        if Q > capk:
            h[r, c] = h[r, c] + (Q - capk) * dt / area
            surv[k] = surv[k] + wp.float64((Q - capk) * dt)
            Q = capk
        hh = h[r, c]
        if hh <= 0.0:
            continue
        avail = hh * area / dt
        want = avail
        if weir_w[k] >= 0.0:
            want = wp.min(avail, cw * weir_w[k] * hh * wp.sqrt(hh))
        room = wp.max(capk - Q, 0.0)
        take = wp.min(want, room)
        if take < want * 0.999:
            sat = sat + 1.0
        Q = Q + take
        h[r, c] = hh - take * dt / area
    if n_portal >= nent:
        Qp = Q
    state[0] = Q
    state[2] = Qp
    state[1] = sat
    vol[0] = vol[0] + wp.float64(Q * dt)


@wp.kernel
def k_hmax_reduce(h: wp.array2d(dtype=wp.float32), out: wp.array(dtype=wp.float32)):
    r, c = wp.tid()
    wp.atomic_max(out, 0, h[r, c])


@wp.kernel
def k_stats(h: wp.array2d(dtype=wp.float32), thr: float, dx: float,
            mask: wp.array2d(dtype=wp.int32), out: wp.array(dtype=wp.float64)):
    # out: [stored volume, flooded area (all), flooded area in corridor]
    r, c = wp.tid()
    hh = h[r, c]
    wp.atomic_add(out, 0, wp.float64(hh * dx * dx))
    if hh > thr:
        wp.atomic_add(out, 1, wp.float64(dx * dx))
        if mask[r, c] > 0:
            wp.atomic_add(out, 2, wp.float64(dx * dx))


def default_device():
    return wp.get_preferred_device()


class Model:
    def __init__(self, z, manning, loss_mps, active, culvert, params, corridor=None,
                 device=None):
        """z, manning, loss_mps, active: 2D numpy arrays (float32/int32).
        culvert: dict(cell_r, cell_c, weir_w) numpy arrays ordered upstream->downstream.
        corridor: int mask of cells counted as 'at risk' for statistics."""
        self.p = params
        self.dev = device or default_device()
        self.shape = z.shape
        d = self.dev
        f32 = lambda a: wp.array(np.ascontiguousarray(a, dtype=np.float32), dtype=wp.float32, device=d)
        i32 = lambda a: wp.array(np.ascontiguousarray(a, dtype=np.int32), dtype=wp.int32, device=d)
        self.z = f32(z)
        self.n = f32(manning)
        self.loss = f32(loss_mps)
        self.active = i32(active)
        self.corr = i32(corridor if corridor is not None else np.zeros(z.shape))
        self.h = wp.zeros(z.shape, dtype=wp.float32, device=d)
        self.hmax = wp.zeros(z.shape, dtype=wp.float32, device=d)
        self.qx = wp.zeros(z.shape, dtype=wp.float32, device=d)
        self.qy = wp.zeros(z.shape, dtype=wp.float32, device=d)
        self.acc = wp.zeros(3, dtype=wp.float64, device=d)
        self.cr = i32(culvert["cell_r"])
        self.cc = i32(culvert["cell_c"])
        self.cww = f32(culvert["weir_w"])
        self.ccap = f32(culvert["cap"])
        self.nent = len(culvert["cell_r"])
        self.n_portal = int(culvert["n_portal"])
        self.cstate = wp.zeros(3, dtype=wp.float32, device=d)
        self.cvol = wp.zeros(1, dtype=wp.float64, device=d)
        self.csurv = wp.zeros(max(self.nent, 1), dtype=wp.float64, device=d)
        self.hm = wp.zeros(1, dtype=wp.float32, device=d)
        self.stat = wp.zeros(3, dtype=wp.float64, device=d)
        self.t = 0.0

    # ------------------------------------------------------------------
    def _hmax_now(self):
        self.hm.zero_()
        wp.launch(k_hmax_reduce, dim=self.shape, inputs=[self.h, self.hm], device=self.dev)
        return float(self.hm.numpy()[0])

    def stats(self):
        self.stat.zero_()
        wp.launch(k_stats, dim=self.shape, inputs=[self.h, self.p.flood_depth_threshold,
                  self.p.dx, self.corr, self.stat], device=self.dev)
        s = self.stat.numpy()
        return dict(stored_m3=s[0], flooded_area_m2=s[1], corridor_flooded_m2=s[2])

    def run(self, t_end, rain_fn, cap_scale=1.0, out_dt=300.0, verbose=True, snapshots=()):
        """Advance to t_end. rain_fn(t)->mm/h. cap_scale multiplies the capacity profile
        (use a huge value for an effectively unlimited conduit).
        Returns dict of time series. snapshots: list of times to save depth maps."""
        p = self.p
        dx = p.dx
        ts = {k: [] for k in ["t", "rain_mmh", "Q_culvert", "Q_portal", "sat_entries", "stored_m3",
                              "flooded_m2", "corridor_flooded_m2", "hmax_m", "dt"]}
        snaps = {}
        snaps_todo = sorted(snapshots)
        next_out = 0.0
        dt = 0.5
        step = 0
        wall0 = time.time()
        while self.t < t_end - 1e-9:
            if step % 10 == 0:
                hm = self._hmax_now()
                dt = min(p.dt_max, p.cfl * dx / np.sqrt(G * max(hm * 1.3, 0.05)))
            dt_s = min(dt, t_end - self.t)
            rain = rain_fn(self.t) / 1000.0 / 3600.0  # m/s
            wp.launch(k_flux_x, dim=self.shape, inputs=[self.h, self.z, self.n, self.qx,
                      dt_s, dx, p.theta, p.h_dry], device=self.dev)
            wp.launch(k_flux_y, dim=self.shape, inputs=[self.h, self.z, self.n, self.qy,
                      dt_s, dx, p.theta, p.h_dry], device=self.dev)
            wp.launch(k_depth, dim=self.shape, inputs=[self.h, self.qx, self.qy, self.loss,
                      self.active, self.hmax, self.acc, dt_s, dx, rain], device=self.dev)
            if self.nent > 0:
                wp.launch(k_culvert, dim=1, inputs=[self.h, self.cr, self.cc, self.cww,
                          self.ccap, float(cap_scale), p.inlet_weir_coeff, dt_s, dx, self.cstate, self.cvol,
                          self.nent, self.n_portal, self.csurv], device=self.dev)
            self.t += dt_s
            step += 1
            if self.t >= next_out - 1e-9:
                st = self.stats()
                cs = self.cstate.numpy()
                ts["t"].append(self.t)
                ts["rain_mmh"].append(rain_fn(self.t))
                ts["Q_culvert"].append(float(cs[0]))
                ts["Q_portal"].append(float(cs[2]))
                ts["sat_entries"].append(float(cs[1]))
                ts["stored_m3"].append(st["stored_m3"])
                ts["flooded_m2"].append(st["flooded_area_m2"])
                ts["corridor_flooded_m2"].append(st["corridor_flooded_m2"])
                ts["hmax_m"].append(self._hmax_now())
                ts["dt"].append(dt_s)
                next_out += out_dt
                if verbose:
                    print(f"  t={self.t/60:6.1f} min  rain={ts['rain_mmh'][-1]:5.1f} mm/h  "
                          f"Qculv={ts['Q_culvert'][-1]:6.2f}  corridor_flood={ts['corridor_flooded_m2'][-1]/1e4:6.2f} ha  "
                          f"hmax={ts['hmax_m'][-1]:.2f}  dt={dt_s:.2f}  [{time.time()-wall0:.0f}s]",
                          flush=True)
            while snaps_todo and self.t >= snaps_todo[0] - 1e-9:
                snaps[snaps_todo.pop(0)] = self.h.numpy().copy()
        a = self.acc.numpy()
        res = {k: np.array(v) for k, v in ts.items()}
        res["snapshots"] = snaps
        res["hmax_map"] = self.hmax.numpy().copy()
        res["h_final"] = self.h.numpy().copy()
        res["surcharge_by_entry_m3"] = self.csurv.numpy().copy()
        res["volumes"] = dict(rain=a[0], loss=a[1], boundary=a[2], culvert=float(self.cvol.numpy()[0]),
                              stored=float(self.stats()["stored_m3"]))
        v = res["volumes"]
        v["mass_error_m3"] = v["rain"] - v["loss"] - v["boundary"] - v["culvert"] - v["stored"]
        res["wall_s"] = time.time() - wall0
        return res
