"""Firm values with cross-holdings, following Elliott, Golub & Jackson (2014).

This module is pure array math, with no agents, graph or Mesa, so it can be
checked on its own.

Notation, for n firms:
    C       cross-holdings: C[i, j] is the fraction of firm j held by firm i
    direct  each firm's own value before failures: cash plus the value of
            its asset holdings (together EGJ's Dp), plus what other firms owe
            it, minus what it owes them
    f       failures: f_i is 1 once firm i has failed, else 0
    b       failure costs: firm i loses b_i once it fails
    O       owed: O[i, j] is what firm j still owes firm i for purchases.
            A failed firm's purchases are cancelled on both sides: its
            sellers lose what it owed them, and it no longer owes it.
    own     own value after failures:
            own_i = direct_i - b_i f_i - sum_j O[i, j] f_j + f_i sum_k O[k, i]
    V       book value: V = C V + own, so V = (I - C)^-1 own
    v       market value: v_i = (1 - sum_k C[k, i]) V_i, the outside holders' part

The sum of v equals the sum of own, which is the sum of direct minus failure
costs. Cross-holdings inflate book values but not the economy's underlying
wealth, and a cancelled purchase moves value between two firms without
destroying it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Valuation:
    """Firm values from one solve, in the model's firm order."""

    book: np.ndarray  # V
    market: np.ndarray  # v
    price: np.ndarray  # V per share
    failed: np.ndarray  # True where a firm has failed
    waves: int  # rounds of the failure cascade; 0 when no firm failed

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
    owed: np.ndarray | None = None,
    failed: np.ndarray | None = None,
) -> Valuation:
    """Solve firm values, applying failures when thresholds are given.

    Failures follow EGJ's algorithm: solve with no failures, mark the firms
    whose market value is below their threshold, charge their failure costs
    and cancel their purchases, and repeat until no new firm fails. Each round
    is one wave of the cascade.

    Args:
        C: Cross-holdings matrix. Every firm must keep some outside holders
            (each column sums to less than 1), so that ``I - C`` is invertible.
        direct: Each firm's own value before failures.
        total_shares: Shares issued by each firm.
        thresholds: Market value below which each firm fails, or None to turn
            failures off.
        failure_costs: Value each firm loses once it fails.
        owed: ``O[i, j]`` is what firm j still owes firm i. When j fails, i
            loses it and j no longer owes it. None means no debts.
        failed: Firms that have already failed. They stay failed, and only
            new failures count as waves. None means none have.

    Returns:
        The firms' book and market values, share prices and failures.
    """
    n = len(direct)
    costs = np.zeros(n) if failure_costs is None else failure_costs
    owed = np.zeros((n, n)) if owed is None else owed
    outside_fraction = 1.0 - C.sum(axis=0)
    failed = np.zeros(n, dtype=bool) if failed is None else failed.copy()
    waves = 0
    while True:
        cancelled = owed * failed  # debts of failed buyers
        own = (
            direct
            - costs * failed
            - cancelled.sum(axis=1)  # sellers lose them
            + cancelled.sum(axis=0)  # failed buyers stop owing
        )
        book = np.linalg.solve(np.eye(n) - C, own)
        market = outside_fraction * book
        if thresholds is None:
            break
        newly_failed = (market < thresholds) & ~failed
        if not newly_failed.any():
            break
        failed |= newly_failed
        waves += 1
    return Valuation(book, market, book / total_shares, failed, waves)
