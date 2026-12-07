"""Primitive assets, following Elliott, Golub, & Jackson (2014).

An asset generates revenue at each step and is divided into shares to accomodate
fractional ownership. It does not track who owns each share. Revenue changes at
each step according to geometric Brownian motion. An asset's value is a fixed
multiple of revenue, so its share price follows the same process.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from mesa import Agent

if TYPE_CHECKING:
    from model import Economy


class Asset(Agent):
    """A primitive asset that generates revenue.

    The model sets every parameter. Their calibrated values, based on recent
    values for large AI firms, are constants in ``model.py``, and the report's
    Initialization appendix provides sources for them.

    Args:
        model: The economy the asset belongs to.
        revenue: Revenue per step.
        revenue_multiple: Asset value per unit of revenue per step.
        growth: Expected growth rate of revenue per step, continuously compounded.
        volatility: Standard deviation of log revenue growth per step.
        total_shares: Shares issued.
    """

    def __init__(
        self,
        model: Economy,
        revenue: float,
        revenue_multiple: float,
        growth: float,
        volatility: float,
        total_shares: float,
    ) -> None:
        super().__init__(model)
        self.revenue = revenue
        self.revenue_multiple = revenue_multiple
        self.growth = growth
        self.volatility = volatility
        self.total_shares = total_shares

    @property
    def share_price(self) -> float:
        """Return the asset's value per share.

        The asset is worth ``revenue_multiple`` times its revenue per step.
        """
        return self.revenue_multiple * self.revenue / self.total_shares

    def step(self) -> None:
        """Move revenue and share price one step along a geometric Brownian motion.

        Revenue is multiplied by exp(growth - volatility**2 / 2 + volatility * z),
        with z standard normal. Revenue stays positive, and its expected value
        grows by a factor of exp(growth) per step.

        To calibrate from a revenue series R, take log growth ln(R[t+1] / R[t]):
        ``volatility`` is its standard deviation, and ``growth`` is its mean
        plus ``volatility**2 / 2``.
        """
        drift = self.growth - 0.5 * self.volatility**2
        self.revenue *= math.exp(drift + self.volatility * self.rng.normal())

    def shock(self, size: float) -> None:
        """Lose ``size`` (a share, 0 to 1) of revenue."""
        self.revenue *= 1.0 - size
