"""Agents: own state and decision rules only.

Rule of thumb: an agent method may change only that agent's own attributes.
Anything that changes two parties at once (a trade, a dividend, an issuance,
a default) is a method on the model, which calls the ownership graph. Agents
read relationships through ``self.model.graph`` and prices through
``self.model.valuation``; they decide by returning an ``Order``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from mesa import Agent

if TYPE_CHECKING:
    from collections.abc import Sequence

    from model import Economy


class Order(NamedTuple):
    buyer: object
    seller: object
    issuer: Asset | Firm
    quantity: float


class Asset(Agent):
    """A primitive revenue source (e.g., a slice of end demand). Its price is exogenous."""

    REVENUE_MULTIPLE = 10.0
    REVENUE_TREND = 0.0
    REVENUE_VOLATILITY = 0.01

    def __init__(
        self,
        model: Economy,
        revenue: float = 100.0,
        total_shares: float = 100.0,
    ) -> None:
        super().__init__(model)
        if total_shares <= 0.0:
            raise ValueError("Assets must issue a positive number of shares.")
        self.revenue = revenue
        self.total_shares = total_shares

    @property
    def value(self) -> float:
        return self.REVENUE_MULTIPLE * self.revenue

    @property
    def share_price(self) -> float:
        return self.value / self.total_shares

    @property
    def held_shares(self) -> float:
        """Shares held by firms."""
        return self.model.graph.held_shares(self)

    @property
    def available_shares(self) -> float:
        """Shares held by outside investors."""
        return self.model.graph.outside_shares(self)

    def step(self) -> None:
        """Evolve revenue (own state only; the model pays it out)."""
        self.revenue *= self.model.rng.lognormal(
            mean=self.REVENUE_TREND - 0.5 * self.REVENUE_VOLATILITY**2,
            sigma=self.REVENUE_VOLATILITY,
        )


class Firm(Agent):
    """A firm holding cash, asset stakes and stakes in other firms."""

    def __init__(
        self,
        model: Economy,
        cash: float = 1000.0,
        total_shares: float = 100.0,
    ) -> None:
        super().__init__(model)
        if total_shares <= 0.0:
            raise ValueError("Firms must issue a positive number of shares.")
        self.cash = cash
        self.total_shares = total_shares

    # ---- valuation reads (as of the model's last revalue()) ----
    @property
    def _index(self) -> int:
        return self.model.graph.firm_index[self]

    @property
    def value(self) -> float:
        """Book value V_i: cash + asset stakes + claims on other firms."""
        return float(self.model.valuation.book[self._index])

    @property
    def market_value(self) -> float:
        """Market value v_i: the part of V_i owned by outside investors."""
        return float(self.model.valuation.market[self._index])

    @property
    def share_price(self) -> float:
        return float(self.model.valuation.price[self._index])

    @property
    def failed(self) -> bool:
        return bool(self.model.valuation.failed[self._index])

    # ---- relationship reads ----
    @property
    def held_shares(self) -> float:
        """This firm's shares held by other firms."""
        return self.model.graph.held_shares(self)

    @property
    def available_shares(self) -> float:
        """This firm's shares held by outside investors."""
        return self.model.graph.outside_shares(self)

    # ---- decisions ----
    def choose_order(self) -> Order | None:
        """Zero-intelligence baseline: a random feasible trade with outside investors."""
        model, graph, outside = self.model, self.model.graph, self.model.outside
        buyable_assets = [a for a in model.assets if graph.outside_shares(a) > 0.0]
        buyable_firms = [
            f
            for f in model.firms
            if f is not self and graph.outside_shares(f) > model.min_outside_shares
        ]
        owned_assets = [a for a, _ in graph.holdings(self, "asset")]
        owned_firms = [f for f, _ in graph.holdings(self, "firm")]

        options = [
            (side, candidates)
            for side, candidates in (
                ("buy", buyable_assets),
                ("sell", owned_assets),
                ("buy", buyable_firms),
                ("sell", owned_firms),
            )
            if candidates
        ]
        if not options:
            return None
        side, candidates = self.random.choice(options)
        issuer = self.choose_partner(candidates)
        if side == "buy":
            return Order(self, outside, issuer, model.trade_size)
        return Order(outside, self, issuer, model.trade_size)

    def choose_partner(self, candidates: Sequence[Asset | Firm]) -> Asset | Firm:
        """Partner selection hook (homophily, return-chasing, ...). Uniform for now."""
        return self.random.choice(candidates)

    def step(self) -> None:
        order = self.choose_order()
        if order is not None:
            self.model.execute_trade(order)
