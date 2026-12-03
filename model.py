"""The economy: the model's schedule and every operation involving two parties."""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
from mesa import Model
from mesa.datacollection import DataCollector

from agents import Asset, Firm
from graph import OutsideInvestors, OwnershipGraph
from valuation import solve_values


class Economy(Model):
    """Assets, firms, outside investors and the ownership graph linking them.

    Args:
        num_assets: Number of assets.
        num_firms: Number of firms.
        initial_cash: Starting cash of each firm.
        trade_size: Shares a firm tries to buy or sell in each trade.
        min_outside_shares: Shares of each firm that outside investors always
            keep. Must be positive, so that firm values can be solved.
        seed: Random seed.
    """

    def __init__(
        self,
        num_assets: int = 10,
        num_firms: int = 10,
        *,
        initial_cash: float = 1000.0,
        trade_size: float = 1.0,
        min_outside_shares: float = 1.0,
        seed: int | None = None,
    ) -> None:
        super().__init__(rng=seed)
        self.trade_size = trade_size
        self.min_outside_shares = min_outside_shares
        self.outside = OutsideInvestors()
        self.graph = OwnershipGraph(
            [Asset(self) for _ in range(num_assets)],
            [Firm(self, cash=initial_cash) for _ in range(num_firms)],
            self.outside,
        )
        # The failure rule is off until calibrate_failures() sets these.
        self.thresholds: np.ndarray | None = None
        self.failure_costs: np.ndarray | None = None
        self.revalue()

        self.datacollector = DataCollector(
            model_reporters={
                "book_value": lambda m: m.valuation.book.sum(),
                "market_value": lambda m: m.valuation.market.sum(),
                "inflation": lambda m: m.valuation.inflation,
                "integration": lambda m: m.graph.cross_holdings().sum(axis=0).mean(),
                "circularity": lambda m: m.graph.circularity(),
                "failures": lambda m: int(m.valuation.failed.sum()),
            }
        )
        self.datacollector.collect(self)

    @property
    def assets(self) -> tuple[Asset, ...]:
        """Return all assets, in the ownership graph's order."""
        return self.graph.assets

    @property
    def firms(self) -> tuple[Firm, ...]:
        """Return all firms, in the ownership graph's order."""
        return self.graph.firms

    def step(self) -> None:
        """Advance the economy by one step.

        1. Assets update their revenue.
        2. Revenue is paid to the assets' holders.
        3. Firms are revalued, which posts share prices for the step.
        4. Firms trade, in random order, at the posted prices.
        5. Firms are revalued again and data is collected.
        """
        self.agents_by_type[Asset].do("step")
        self.distribute_revenue()
        self.revalue()
        self.agents_by_type[Firm].shuffle_do("step")
        self.revalue()
        self.datacollector.collect(self)

    def distribute_revenue(self) -> None:
        """Pay each asset's revenue to its holders in proportion to their shares."""
        for asset in self.assets:
            per_share = asset.revenue / asset.total_shares
            for holder, shares in self.graph.holders(asset):
                holder.cash += per_share * shares
            self.outside.cash += per_share * self.graph.outside_shares(asset)

    def revalue(self) -> None:
        """Solve firm values and store them in ``self.valuation``."""
        asset_values = np.array([asset.value for asset in self.assets])
        cash = np.array([firm.cash for firm in self.firms])
        self.valuation = solve_values(
            self.graph.cross_holdings(),
            cash + self.graph.asset_holdings() @ asset_values,
            np.array([firm.total_shares for firm in self.firms]),
            thresholds=self.thresholds,
            failure_costs=self.failure_costs,
        )

    def execute_trade(
        self,
        buyer: Firm | OutsideInvestors,
        seller: Firm | OutsideInvestors,
        issuer: Asset | Firm,
        quantity: float,
    ) -> None:
        """Trade shares of ``issuer`` at its posted price.

        The quantity is cut so that the seller sells only what it holds,
        outside investors keep ``min_outside_shares`` of every firm, and a
        buying firm spends only the cash it has. Shares with a price of zero
        or less (possible after failure costs) do not trade.

        Args:
            buyer: The buying firm, or outside investors.
            seller: The selling firm, or outside investors.
            issuer: The asset or firm whose shares are traded.
            quantity: Shares the buyer wants.
        """
        price = issuer.share_price
        if price <= 0.0:
            return
        quantity = min(quantity, self.graph.shares(seller, issuer))
        if seller is self.outside and isinstance(issuer, Firm):
            quantity = min(
                quantity, self.graph.outside_shares(issuer) - self.min_outside_shares
            )
        if buyer is not self.outside:
            quantity = min(quantity, buyer.cash / price)
        if quantity <= 0.0:
            return
        buyer.cash -= quantity * price
        seller.cash += quantity * price
        self.graph.move_shares(issuer, seller, buyer, quantity)

    def calibrate_failures(self, threshold: float, cost: float) -> None:
        """Turn on the failure rule, calibrated to current firm values.

        Call it after a burn-in period, just before a shock.

        Args:
            threshold: A firm fails when its market value falls below this
                share of its current market value.
            cost: A firm that fails loses this share of its current book value.
        """
        self.thresholds = threshold * self.valuation.market
        self.failure_costs = cost * self.valuation.book
        self.revalue()

    def shock_revenue(self, factor: float, assets: Iterable[Asset]) -> None:
        """Multiply the revenue of ``assets`` by ``factor``, then revalue firms."""
        for asset in assets:
            asset.revenue *= factor
        self.revalue()
