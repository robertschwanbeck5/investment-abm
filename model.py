"""The Economy: owns the schedule and every multi-party operation."""

from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple

import numpy as np
from mesa import Model
from mesa.datacollection import DataCollector

from agents import Asset, Firm, Order
from graph import OutsideInvestors, OwnershipGraph
from valuation import Valuation, solve_values


class Trade(NamedTuple):
    step: int
    buyer: object
    seller: object
    issuer: Asset | Firm
    quantity: float
    price: float


class Economy(Model):
    """Assets, firms, outside investors, and the ownership graph linking them.

    Each step:
      1. assets evolve revenue
      2. revenue is paid to holders (firms and outside investors)
      3. revalue: prices are posted for the period
      4. firms trade, in random order, at posted prices
      5. revalue again and collect data
    """

    def __init__(
        self,
        num_assets: int = 10,
        num_firms: int = 10,
        *,
        initial_cash: float = 1000.0,
        trade_size: float = 1.0,
        min_outside_shares: float = 1.0,
        failure_threshold: float | None = None,
        failure_cost: float = 0.0,
        seed: int | None = None,
    ) -> None:
        super().__init__(rng=seed)
        self.trade_size = trade_size
        self.min_outside_shares = min_outside_shares
        self.outside = OutsideInvestors()
        assets = [Asset(self) for _ in range(num_assets)]
        firms = [Firm(self, cash=initial_cash) for _ in range(num_firms)]
        self.graph = OwnershipGraph(assets, firms, self.outside)
        self.trades: list[Trade] = []
        self.step_count = 0

        self.thresholds: np.ndarray | None = None
        self.failure_costs: np.ndarray | None = None
        self.revalue()
        if failure_threshold is not None:
            self.calibrate_failures(failure_threshold, failure_cost)

        self.datacollector = DataCollector(
            model_reporters={
                "book_value": lambda m: m.valuation.book.sum(),
                "market_value": lambda m: m.valuation.market.sum(),
                "inflation": lambda m: m.valuation.inflation,
                "integration": lambda m: m.graph.cross_holdings().sum(axis=0).mean(),
                "circularity": lambda m: m.graph.circularity(),
                "failures": lambda m: int(m.valuation.failed.sum()),
                "outside_cash": lambda m: m.outside.cash,
            },
            agenttype_reporters={
                Firm: {"cash": "cash", "value": "value", "price": "share_price"}
            },
        )
        self.datacollector.collect(self)

    @property
    def assets(self) -> tuple[Asset, ...]:
        return self.graph.assets

    @property
    def firms(self) -> tuple[Firm, ...]:
        return self.graph.firms

    # ------------------------------------------------------------------ step
    def step(self) -> None:
        self.step_count += 1
        self.agents.select(agent_type=Asset).do("step")
        self.distribute_revenue()
        self.revalue()
        self.agents.select(agent_type=Firm).shuffle_do("step")
        self.revalue()
        self.datacollector.collect(self)

    # ----------------------------------------------------------- operations
    def distribute_revenue(self) -> None:
        """Pay each asset's revenue to its holders pro rata."""
        for asset in self.assets:
            per_share = asset.revenue / asset.total_shares
            for holder, shares in self.graph.holders(asset):
                holder.cash += per_share * shares
            self.outside.cash += per_share * self.graph.outside_shares(asset)

    def revalue(self) -> Valuation:
        """Recompute (and cache) firm values from cash, asset stakes and cross-holdings."""
        asset_values = np.array([asset.value for asset in self.assets])
        direct = np.array([firm.cash for firm in self.firms])
        direct = direct + self.graph.asset_holdings() @ asset_values
        self.valuation = solve_values(
            self.graph.cross_holdings(),
            direct,
            np.array([firm.total_shares for firm in self.firms]),
            thresholds=self.thresholds,
            failure_costs=self.failure_costs,
        )
        return self.valuation

    def price(self, issuer: Asset | Firm) -> float:
        if self.graph.kind(issuer) == "asset":
            return issuer.share_price
        return float(self.valuation.price[self.graph.firm_index[issuer]])

    def execute_trade(self, order: Order) -> float:
        """Settle an order at the posted price; return the quantity actually traded.

        Market rules live here (not in the graph): the seller can only sell what
        it holds, outside investors keep a minimum float in every firm, a firm
        buyer can only spend the cash it has, and shares with a non-positive
        price (possible after failure costs) do not trade.
        """
        buyer, seller, issuer, quantity = order
        if buyer is seller or quantity <= 0.0:
            return 0.0
        if issuer is buyer or issuer is seller:
            raise ValueError("Buybacks and primary issuance are not modeled yet.")

        quantity = min(quantity, self.graph.shares(seller, issuer))
        if seller is self.outside and self.graph.kind(issuer) == "firm":
            quantity = min(
                quantity, self.graph.outside_shares(issuer) - self.min_outside_shares
            )
        price = self.price(issuer)
        if price <= 0.0:
            return 0.0
        if buyer is not self.outside:
            quantity = min(quantity, buyer.cash / price)
        if quantity <= 0.0:
            return 0.0

        cost = quantity * price
        buyer.cash -= cost
        seller.cash += cost
        self.graph.move_shares(issuer, seller, buyer, quantity)
        self.trades.append(Trade(self.step_count, buyer, seller, issuer, quantity, price))
        return quantity

    def calibrate_failures(self, threshold: float, cost: float) -> None:
        """EGJ-style failure rule, calibrated to current values.

        A firm fails when its market value drops below ``threshold`` x its current
        market value, and loses ``cost`` x its current book value when it does.
        Call after a burn-in period, right before a shock experiment.
        """
        valuation = self.revalue()
        self.thresholds = threshold * valuation.market
        self.failure_costs = cost * valuation.book
        self.revalue()

    def shock_revenue(
        self, factor: float, assets: Iterable[Asset] | None = None
    ) -> Valuation:
        """Demand shortfall: scale revenue of ``assets`` (default: all), then revalue."""
        for asset in self.assets if assets is None else assets:
            asset.revenue *= factor
        return self.revalue()
