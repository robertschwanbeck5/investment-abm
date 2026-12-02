"""Firm values with cross-holdings, following Elliott, Golub & Jackson (2014).

This module is pure array math, with no agents, graph or Mesa, so it can be
checked on its own.

Notation, for n firms:
    C       cross-holdings: C[i, j] is the fraction of firm j held by firm i
    direct  each firm's cash plus the value of its asset stakes
    b       failure costs: b_i is charged only while firm i has failed
    V       book value: V = C V + direct - b, so V = (I - C)^-1 (direct - b)
    v       market value: v_i = (1 - sum_k C[k, i]) V_i, the outside holders' part

The sum of v equals the sum of (direct - b): cross-holdings inflate book
values but not the economy's underlying wealth.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Valuation:
    """Firm values from one solve, in the ownership graph's firm order."""

    book: np.ndarray  # V
    market: np.ndarray  # v
    price: np.ndarray  # V per share
    failed: np.ndarray  # True where a firm is below its failure threshold

    @property
    def inflation(self) -> float:
        """Return total book value divided by total market value."""
        return float(self.book.sum() / self.market.sum())


def solve_values(
    C: np.ndarray,
    direct: np.ndarray,
    total_shares: np.ndarray,
    *,
    thresholds: np.ndarray | None = None,
    failure_costs: np.ndarray | None = None,
) -> Valuation:
    """Solve firm values, applying failures when thresholds are given.

    Failures follow EGJ's algorithm: solve with no failures, mark the firms
    whose market value is below their threshold, charge their failure costs,
    and repeat until no new firm fails. Each round is one wave of a cascade.

    Args:
        C: Cross-holdings matrix. Every firm must keep some outside holders
            (each column sums to less than 1), so that ``I - C`` is invertible.
        direct: Each firm's cash plus the value of its asset stakes.
        total_shares: Shares issued by each firm.
        thresholds: Market value below which each firm fails, or None to turn
            failures off.
        failure_costs: Value each firm loses once it fails. Required when
            ``thresholds`` is given.

    Returns:
        The firms' book and market values, share prices and failures.
    """
    n = len(direct)
    outside_fraction = 1.0 - C.sum(axis=0)
    failed = np.zeros(n, dtype=bool)
    while True:
        costs = 0.0 if failure_costs is None else failure_costs * failed
        book = np.linalg.solve(np.eye(n) - C, direct - costs)
        market = outside_fraction * book
        if thresholds is None:
            break
        newly_failed = (market < thresholds) & ~failed
        if not newly_failed.any():
            break
        failed |= newly_failed
    return Valuation(book, market, book / total_shares, failed)
