"""Agents: assets and firms.

An agent method changes only that agent's own attributes. Anything that
changes two parties at once, such as a trade or a revenue payment, is a method
on the model. Agents read holdings from ``self.model.graph`` and firm values
from ``self.model.valuation``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mesa import Agent

if TYPE_CHECKING:
    from model import Economy


class Asset(Agent):
    """A primitive asset, such as a revenue source. Its value is exogenous.

    Args:
        model: The economy the asset belongs to.
        revenue: Revenue the whole asset generates each step.
        total_shares: Shares the asset has issued.
    """

    REVENUE_MULTIPLE = 10.0  # asset value per unit of revenue
    REVENUE_TREND = 0.0  # on average, revenue grows by e^REVENUE_TREND per step
    REVENUE_VOLATILITY = 0.01  # standard deviation of log revenue growth per step

    def __init__(
        self,
        model: Economy,
        revenue: float = 100.0,
        total_shares: float = 100.0,
    ) -> None:
        super().__init__(model)
        self.revenue = revenue
        self.total_shares = total_shares

    @property
    def value(self) -> float:
        """Return the value of the whole asset."""
        return self.REVENUE_MULTIPLE * self.revenue

    @property
    def share_price(self) -> float:
        """Return the value of one share."""
        return self.value / self.total_shares

    def step(self) -> None:
        """Multiply revenue by a random lognormal growth factor."""
        # Subtracting half the variance makes the factor's mean e^REVENUE_TREND.
        self.revenue *= self.model.rng.lognormal(
            mean=self.REVENUE_TREND - 0.5 * self.REVENUE_VOLATILITY**2,
            sigma=self.REVENUE_VOLATILITY,
        )


class Firm(Agent):
    """A firm that holds cash, asset stakes and stakes in other firms.

    Args:
        model: The economy the firm belongs to.
        cash: Starting cash.
        total_shares: Shares the firm has issued.
    """

    def __init__(
        self,
        model: Economy,
        cash: float = 1000.0,
        total_shares: float = 100.0,
    ) -> None:
        super().__init__(model)
        self.cash = cash
        self.total_shares = total_shares

    @property
    def share_price(self) -> float:
        """Return book value per share, as of the model's last revaluation."""
        return float(self.model.valuation.price[self.model.graph.firm_index[self]])

    def step(self) -> None:
        """Make one random trade with outside investors.

        This is a zero-intelligence baseline. The firm picks at random among
        the kinds of trade it can make (buy or sell, an asset or a firm), then
        picks a random issuer of that kind and trades ``trade_size`` shares.
        """
        model, graph = self.model, self.model.graph
        held = [issuer for issuer, _ in graph.holdings(self)]
        buyable_firms = [
            f
            for f in model.firms
            if f is not self and graph.outside_shares(f) > model.min_outside_shares
        ]
        options = [
            ("buy", [a for a in model.assets if graph.outside_shares(a) > 0.0]),
            ("sell", [issuer for issuer in held if isinstance(issuer, Asset)]),
            ("buy", buyable_firms),
            ("sell", [issuer for issuer in held if isinstance(issuer, Firm)]),
        ]
        options = [(side, issuers) for side, issuers in options if issuers]
        if not options:
            return
        side, issuers = self.random.choice(options)
        issuer = self.random.choice(issuers)
        if side == "buy":
            model.execute_trade(self, model.outside, issuer, model.trade_size)
        else:
            model.execute_trade(model.outside, self, issuer, model.trade_size)
