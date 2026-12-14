"""FP4 statistics for paired comparisons between conditions. Pure Python, no model calls.

Every FP4 condition runs the same tasks, so two conditions are compared task by task (paired on
task_id and trial), not as two independent samples. For a pair of conditions X and Y on the same tasks:

    both solved  a     X only  b
    Y only       c     neither d

  mcnemar_exact   two-sided exact McNemar test: under "X and Y succeed equally often", the b + c
                  discordant tasks split between X and Y like fair coin flips. Exact binomial rather
                  than the chi-square approximation, since b + c is small at 30 tasks.
  paired_diff_ci  95% interval for the success-rate difference X - Y = (b - c) / n, Newcombe's
                  method 10 (Wilson intervals of each rate combined with the paired correlation).
                  Stays inside [-1, 1] and behaves at 0 or n successes, unlike the Wald interval.
  holm            Holm step-down adjustment of a family of p-values (controls the family-wise error
                  rate, never less powerful than Bonferroni).

Wilson intervals for single rates are metrics.success_ci; this module reuses it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from handoff.metrics import success_ci


@dataclass(frozen=True)
class Paired:
    """Counts of a paired 2x2 table: a both solved, b only X, c only Y, d neither."""
    a: int
    b: int
    c: int
    d: int

    @property
    def n(self) -> int:
        return self.a + self.b + self.c + self.d

    @property
    def rate_x(self) -> float:
        return (self.a + self.b) / self.n if self.n else 0.0

    @property
    def rate_y(self) -> float:
        return (self.a + self.c) / self.n if self.n else 0.0

    @property
    def diff(self) -> float:
        return (self.b - self.c) / self.n if self.n else 0.0


def pair(x: dict, y: dict) -> Paired:
    """Pair two {key: solved} maps on their shared keys (keys present in only one are dropped)."""
    keys = x.keys() & y.keys()
    a = sum(x[k] and y[k] for k in keys)
    b = sum(x[k] and not y[k] for k in keys)
    c = sum(not x[k] and y[k] for k in keys)
    return Paired(a, b, c, len(keys) - a - b - c)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts b and c."""
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(math.comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m
    return min(1.0, 2 * tail)


def paired_diff_ci(t: Paired, z: float = 1.96) -> tuple[float, float]:
    """Newcombe (1998) method 10 interval for rate_x - rate_y on paired data."""
    n = t.n
    if n == 0:
        return (0.0, 0.0)
    p1, p2 = t.rate_x, t.rate_y
    l1, u1 = success_ci(t.a + t.b, n, z)
    l2, u2 = success_ci(t.a + t.c, n, z)
    # correlation of the two outcomes, continuity-corrected as in method 10; 0 when a margin is empty
    denom = (t.a + t.b) * (t.c + t.d) * (t.a + t.c) * (t.b + t.d)
    ad_bc = t.a * t.d - t.b * t.c
    num = max(ad_bc - n / 2, 0) if ad_bc > 0 else ad_bc
    phi = num / math.sqrt(denom) if denom else 0.0
    lo = math.sqrt(max(0.0, (p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2))
    hi = math.sqrt(max(0.0, (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2))
    return (max(-1.0, t.diff - lo), min(1.0, t.diff + hi))


def holm(pvalues: list[float]) -> list[float]:
    """Holm-adjusted p-values, in the input order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    out = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        out[i] = running
    return out
