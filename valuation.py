"""Firm valuation with cross-holdings (Elliott, Golub & Jackson 2014).

Pure functions on arrays: no agents, no graph, no Mesa. This keeps the math
testable on its own (e.g., against worked examples from the paper).

Notation (n firms):
    C       cross-holdings, C[i, j] = fraction of firm j held by firm i
    direct  value of each firm's primitive holdings (cash + asset stakes)
    V       book value,   V = C V + direct - b   =>  V = (I - C)^-1 (direct - b)
    v       market value, v_i = (1 - sum_k C[k, i]) * V_i   (outside holders' claim)
    b       failure costs, b_i = beta_i if firm i is below its threshold

Sum of v equals sum of (direct - b): cross-holdings inflate book values but
not the economy's underlying wealth. Sum of V / sum of v measures that inflation.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Valuation:
    book: np.ndarray  # V
    market: np.ndarray  # v
    price: np.ndarray  # V / total shares (a share carries a pro-rata claim on V)
    failed: np.ndarray  # bool

    @property
    def inflation(self) -> float:
        total_market = self.market.sum()
        return float(self.book.sum() / total_market) if total_market else float("nan")


def solve_values(
    C: np.ndarray,
    direct: np.ndarray,
    total_shares: np.ndarray,
    *,
    thresholds: np.ndarray | None = None,
    failure_costs: np.ndarray | None = None,
) -> Valuation:
    """Solve book and market values, applying EGJ failure costs if thresholds are given.

    Failures are found with EGJ's iterative algorithm: start with no failures,
    solve, mark firms whose market value is below threshold, charge their
    failure costs, and repeat until no new firm fails. Each round is one
    "wave" of the cascade; the final failed set is the best-case equilibrium.
    """
    n = len(direct)
    if n == 0:
        empty = np.zeros(0)
        return Valuation(empty, empty, empty, np.zeros(0, dtype=bool))

    outside_fraction = 1.0 - C.sum(axis=0)
    if (outside_fraction <= 0.0).any():
        bad = np.flatnonzero(outside_fraction <= 0.0).tolist()
        raise ValueError(
            f"Firms at indices {bad} have no outside shareholders; "
            "every firm must keep an external ownership stake."
        )
    # Column sums < 1 imply spectral radius < 1, so I - C is invertible.

    A = np.eye(n) - C
    costs = np.zeros(n) if failure_costs is None else np.asarray(failure_costs)
    failed = np.zeros(n, dtype=bool)
    while True:
        book = np.linalg.solve(A, direct - costs * failed)
        market = outside_fraction * book
        if thresholds is None:
            break
        newly_failed = (market < thresholds) & ~failed
        if not newly_failed.any():
            break
        failed |= newly_failed
    return Valuation(book, market, book / total_shares, failed)
