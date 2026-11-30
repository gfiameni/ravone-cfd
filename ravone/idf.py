"""Rough rainfall-frequency context for Bologna (used ONLY to label results).

Annual-maximum rainfall at the Bologna S.L. raingauge, Gumbel fit:
    h(d, T) = xi(d) - alpha(d) * ln(-ln(1 - 1/T))
Parameters from: "Analisi di frequenza congiunta degli ..." (Univ. Bologna thesis,
A.A. 2006-07, Table 3.1) https://amslaurea.unibo.it/id/eprint/64/1/Microsoft_Word_-_TESI.pdf

CAVEATS: historical series (pre-2007), single station, no climate-change trend and
no areal reduction.  Recent Emilia-Romagna events (May 2023, Sept 2024) exceeded
these quantiles.  Replace with current Arpae / Autorita' di Bacino del Reno LSPP
before drawing any engineering conclusion.
"""
import numpy as np

# duration (h) -> (xi mm, alpha mm)
GUMBEL = {1: (19.22, 7.12), 3: (27.16, 7.66), 6: (34.99, 9.12), 12: (46.18, 12.68),
          24: (58.87, 17.25)}


def depth_mm(duration_h, T):
    xi, a = GUMBEL[duration_h]
    return xi - a * np.log(-np.log(1.0 - 1.0 / T))


def return_period(duration_h, h_mm):
    """Return period (years) of a rainfall depth over a standard duration."""
    xi, a = GUMBEL[duration_h]
    F = np.exp(-np.exp(-(h_mm - xi) / a))
    return 1.0 / (1.0 - F)


def table(Ts=(2, 5, 10, 20, 50, 100, 200)):
    return {d: {T: float(depth_mm(d, T)) for T in Ts} for d in GUMBEL}
