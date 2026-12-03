"""Firms, the model's only agents.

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
    """An AI firm with end-user revenue, cash and stakes in other firms.

    Args:
        model: The economy the firm belongs to.
        index: The firm's row and column in the model's matrices.
        end_user_revenue: Revenue per step from end users, outside the network.
        cash: Starting cash.
        total_shares: Shares issued. Outside investors hold all of them at
            the start.
    """

    def __init__(
        self,
        model: Economy,
        index: int,
        end_user_revenue: float,
        cash: float,
        total_shares: float = 100.0,
    ) -> None:
        super().__init__(model)
        self.index = index
        self.end_user_revenue = end_user_revenue
        self.cash = cash
        self.total_shares = total_shares
        self.shocked = False

    @property
    def circular_revenue(self) -> float:
        """Return the revenue per step other firms have committed to pay.

        This is the total ``per_step`` on the firm's incoming commitment edges.
        """
        return float(self.model.commitments.in_degree(self, weight="per_step"))

    @property
    def book_value(self) -> float:
        return float(self.model.valuation.book[self.index])

    @property
    def share_price(self) -> float:
        return float(self.model.valuation.price[self.index])

    @property
    def failed(self) -> bool:
        return bool(self.model.valuation.failed[self.index])

    def shock(self, size: float) -> None:
        """Lose ``size`` (a share, 0 to 1) of end-user revenue."""
        self.end_user_revenue *= 1.0 - size
        self.shocked = True

    def step(self) -> None:
        """Maybe invest in a randomly chosen other firm.

        This is the simplest rule from the proposal. With probability
        ``invest_prob`` the firm invests ``invest_share`` of its cash in a
        random other firm.
        """
        model = self.model
        if self.random.random() >= model.invest_prob:
            return
        target = self.random.choice([firm for firm in model.firms if firm is not self])
        model.invest(self, target, model.invest_share * self.cash)
