"""Small, separately tested statistics helpers (no hidden defaults)."""
from __future__ import annotations

import math

from scipy.stats import fisher_exact


def safe_ratio(num, den):
    """num/den, or None when the denominator is missing or zero (never NaN/inf)."""
    if num is None or den is None or den == 0:
        return None
    return num / den


def wilson_interval(k: int, n: int, z: float = 1.96):
    """Wilson score interval for a proportion k/n. (None, None) when n == 0."""
    if n is None or n <= 0:
        return (None, None)
    p = k / n
    z2 = z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def fisher_p(a: int, b: int, c: int, d: int):
    """Two-sided Fisher exact p for [[a,b],[c,d]]; None if a margin is empty."""
    if min(a, b, c, d) < 0 or (a + b) == 0 or (c + d) == 0 or (a + c) == 0 or (b + d) == 0:
        return None
    return float(fisher_exact([[a, b], [c, d]])[1])


def bh_qvalues(pvals):
    """Benjamini-Hochberg FDR q-values; None entries stay None."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    q = [None] * len(pvals)
    if m == 0:
        return q
    order = sorted(idx, key=lambda i: pvals[i])
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, pvals[i] * m / rank)
        q[i] = running
    return q
