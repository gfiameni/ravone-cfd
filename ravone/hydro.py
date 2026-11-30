"""DEM hydrology helpers: priority-flood, D8 routing, contributing catchment."""
import heapq

import numpy as np
from numba import njit

_DR = np.array([-1, -1, 0, 1, 1, 1, 0, -1])
_DC = np.array([0, 1, 1, 1, 0, -1, -1, -1])


@njit(cache=True)
def _priority_flood(z, dr, dc):
    """Return (receiver index per cell, processing order). Barnes et al. 2014 (eps-free).

    Receiver of a cell = the neighbour from which it was first reached, i.e. the
    D8 path on the depression-filled surface. Border cells receive -1.
    """
    nr, nc = z.shape
    n = nr * nc
    recv = -np.ones(n, np.int64)
    closed = np.zeros(n, np.uint8)
    order = np.empty(n, np.int64)
    # manual binary heap keyed by filled elevation
    hk = np.empty(n + 8, np.float64)
    hv = np.empty(n + 8, np.int64)
    hn = 0
    for r in range(nr):
        for c in range(nc):
            if r == 0 or c == 0 or r == nr - 1 or c == nc - 1:
                i = r * nc + c
                closed[i] = 1
                k = hn
                hk[k] = z[r, c]
                hv[k] = i
                hn += 1
                while k > 0:
                    p = (k - 1) // 2
                    if hk[p] > hk[k]:
                        hk[p], hk[k] = hk[k], hk[p]
                        hv[p], hv[k] = hv[k], hv[p]
                        k = p
                    else:
                        break
    filled = z.copy()
    cnt = 0
    while hn > 0:
        key = hk[0]
        i = hv[0]
        hn -= 1
        hk[0] = hk[hn]
        hv[0] = hv[hn]
        k = 0
        while True:
            l = 2 * k + 1
            rr = l + 1
            m = k
            if l < hn and hk[l] < hk[m]:
                m = l
            if rr < hn and hk[rr] < hk[m]:
                m = rr
            if m == k:
                break
            hk[m], hk[k] = hk[k], hk[m]
            hv[m], hv[k] = hv[k], hv[m]
            k = m
        order[cnt] = i
        cnt += 1
        r = i // nc
        c = i % nc
        for d in range(8):
            r2 = r + dr[d]
            c2 = c + dc[d]
            if r2 < 0 or c2 < 0 or r2 >= nr or c2 >= nc:
                continue
            j = r2 * nc + c2
            if closed[j]:
                continue
            closed[j] = 1
            recv[j] = i
            v = z[r2, c2]
            if v < key:
                v = key
            filled[r2, c2] = v
            k = hn
            hk[k] = v
            hv[k] = j
            hn += 1
            while k > 0:
                p = (k - 1) // 2
                if hk[p] > hk[k]:
                    hk[p], hk[k] = hk[k], hk[p]
                    hv[p], hv[k] = hv[k], hv[p]
                    k = p
                else:
                    break
    return recv, order, filled


@njit(cache=True)
def _propagate(recv, order, seed):
    """flag[i] = seed[i] or flag[recv[i]] -- order guarantees receivers come first.
    Here we need the *upstream* direction: a cell is in the catchment if the D8 path
    from it reaches a seed. Receivers are processed first, so a forward pass works."""
    flag = seed.copy()
    for k in range(order.size):
        i = order[k]
        if flag[i]:
            continue
        j = recv[i]
        if j >= 0 and flag[j]:
            flag[i] = 1
    return flag


def contributing_catchment(z, seed_mask):
    """Cells whose D8 path (on the depression-filled DEM) reaches any seed cell."""
    recv, order, filled = _priority_flood(z.astype(np.float64), _DR, _DC)
    flag = _propagate(recv, order, seed_mask.ravel().astype(np.uint8))
    return flag.reshape(z.shape).astype(bool), filled
