"""Firms, which hold assets and invest in each other,  following Elliott, Golub,
& Jackson (2014).

An agent method changes only that agent's own attributes. Anything that
changes two firms at once, such as an investment or a purchase, is a method on
the model. Firms read their values from ``self.model.valuation``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mesa import Agent

if TYPE_CHECKING:
    from model import Economy


class Firm(Agent):
    """An AI firm with stakes in assets, cash and stakes in other firms.

    The model tracks which assets the firm holds, in ``model.asset_ownership``.
    The firm earns its share of each asset's end-user revenue. The model sets
    the starting values, which are constants in ``model.py``.

    Args:
        model: The economy the firm belongs to.
        index: The firm's row and column in the model's matrices.
        cash: Starting cash.
        total_shares: Shares issued. Outside investors hold all of them at
            the start.
    """

    def __init__(
        self,
        model: Economy,
        index: int,
        cash: float,
        total_shares: float,
    ) -> None:
        super().__init__(model)
        self.index = index
        self.cash = cash
        self.total_shares = total_shares
        self.shocked = False

    @property
    def asset_revenue(self) -> float:
        """Return the firm's share of its assets' end-user revenue per step.

        Each asset contributes its revenue times the fraction of its shares
        the firm holds.
        """
        return sum(
            shares / asset.total_shares * asset.revenue
            for _, asset, shares in self.model.asset_ownership.out_edges(
                self, data="shares"
            )
        )

    @property
    def asset_value(self) -> float:
        """Return the value of the firm's asset holdings, EGJ's (Dp)_i.

        Each holding is worth its shares times the asset's share price.
        """
        return sum(
            shares * asset.share_price
            for _, asset, shares in self.model.asset_ownership.out_edges(
                self, data="shares"
            )
        )

    @property
    def circular_revenue(self) -> float:
        """Return the revenue per step other firms have committed to pay.

        This is the total ``per_step`` on the firm's incoming commitment edges.
        It is a flow, for reporting. Firm values count ``owed_to`` instead.
        """
        return float(self.model.commitments.in_degree(self, weight="per_step"))

    @property
    def owed_to(self) -> float:
        """Return what other firms still owe this firm for its products."""
        return float(self.model.owed()[self.index].sum())

    @property
    def owed_by(self) -> float:
        """Return what this firm still owes other firms for their products."""
        return float(self.model.owed()[:, self.index].sum())

    @property
    def book_value(self) -> float:
        return float(self.model.valuation.book[self.index])

    @property
    def share_price(self) -> float:
        return float(self.model.valuation.price[self.index])

    @property
    def failed(self) -> bool:
        return bool(self.model.valuation.failed[self.index])

    def step(self) -> None:
        """Maybe invest ``invest_share`` of cash in another firm.

        With probability ``invest_prob`` the firm invests. With
        ``invest_by_value`` on, it picks each target with probability
        proportional to its book value, the value its shares are priced at,
        as a value-weighted portfolio would. Larger firms attract more
        investment and grow larger (preferential attachment). With it off, it
        picks a firm at random, the proposal's test rule. Failed firms
        neither invest nor receive investment.
        """
        model = self.model
        if self.failed or self.random.random() >= model.invest_prob:
            return
        others = [firm for firm in model.firms if firm is not self and not firm.failed]
        if not others:
            return
        if model.invest_by_value:
            values = [firm.book_value for firm in others]
            target = self.random.choices(others, weights=values)[0]
        else:
            target = self.random.choice(others)
        model.invest(self, target, model.invest_share * self.cash)
