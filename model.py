"""The economy: the model's schedule and every operation involving two firms."""

from __future__ import annotations

import networkx as nx
import numpy as np
from mesa import Model
from mesa.datacollection import DataCollector

from agents import Firm
from valuation import solve_values

MULTIPLE = 10.0  # firm value per unit of revenue per step
MARGIN = 0.2  # share of revenue kept as cash; the rest pays costs outside the network
COMMITMENT_STEPS = 10  # steps over which a purchase commitment is paid
START_CASH = 1000.0  # each firm's cash at the start
MEAN_REVENUE = 100.0  # average end-user revenue per step at the start
REVENUE_SPREAD = 0.5  # standard deviation of log end-user revenue across firms


class Economy(Model):
    """AI firms that invest in each other, then face a demand shock.

    Steps 1 to ``invest_steps`` are the investment phase. The step after that
    is the shock: end-user revenue falls for some firms, failures cascade, and
    the run ends.

    Firms are linked by two NetworkX graphs over the same nodes, one for each
    half of a circular deal:

    - ``ownership``: an edge investor -> investee carries the ``shares`` the
      investor holds.
    - ``commitments``: an edge buyer -> seller for each purchase commitment,
      carrying ``per_step`` (payment per step) and ``steps_left``. One pair of
      firms can have several commitments, so it is a MultiDiGraph.

    Args:
        num_firms: Number of firms.
        k: Share of each investment the investee commits to spend on the
            investor's products. 0 is the baseline without circular investment.
        invest_steps: Length of the investment phase.
        invest_prob: Chance that a firm invests in a given step.
        invest_share: Share of its cash a firm invests when it does.
        shock_size: Share of end-user revenue each shocked firm loses.
        shock_share: Share of firms the shock hits, chosen at random.
        threshold: A firm fails when its market value falls below this share
            of its market value just before the shock.
        failure_cost: A firm that fails loses this share of its book value
            just before the shock.
        seed: Random seed.
    """

    def __init__(
        self,
        num_firms: int = 10,
        k: float = 0.5,
        *,
        invest_steps: int = 50,
        invest_prob: float = 0.2,
        invest_share: float = 0.1,
        shock_size: float = 0.8,
        shock_share: float = 0.3,
        threshold: float = 0.8,
        failure_cost: float = 0.3,
        seed: int | None = None,
    ) -> None:
        super().__init__(rng=seed)
        self.k = k
        self.invest_steps = invest_steps
        self.invest_prob = invest_prob
        self.invest_share = invest_share
        self.shock_size = shock_size
        self.shock_share = shock_share
        self.threshold = threshold
        self.failure_cost = failure_cost

        # Revenue is lognormal across firms, with mean MEAN_REVENUE.
        revenues = MEAN_REVENUE * self.rng.lognormal(
            -0.5 * REVENUE_SPREAD**2, REVENUE_SPREAD, num_firms
        )
        self.firms = tuple(
            Firm(self, i, revenue, START_CASH) for i, revenue in enumerate(revenues)
        )
        self.ownership = nx.DiGraph()
        self.ownership.add_nodes_from(self.firms)
        self.commitments = nx.MultiDiGraph()
        self.commitments.add_nodes_from(self.firms)
        # Failures are off until the shock sets these.
        self.thresholds: np.ndarray | None = None
        self.failure_costs: np.ndarray | None = None
        self.revalue()

        self.datacollector = DataCollector(
            model_reporters={
                "book_value": lambda m: m.valuation.book.sum(),
                "market_value": lambda m: m.valuation.market.sum(),
                "inflation": lambda m: m.valuation.inflation,
                "circular_share": lambda m: (
                    MULTIPLE * m.commitments.size(weight="per_step") / m.own_values.sum()
                ),
                "concentration": lambda m: concentration(m.valuation.book),
                "integration": lambda m: m.cross_holdings().sum(axis=0).mean(),
                "failures": lambda m: int(m.valuation.failed.sum()),
                "contagion_failures": lambda m: sum(
                    firm.failed and not firm.shocked for firm in m.firms
                ),
                "waves": lambda m: m.valuation.waves,
            },
            agent_reporters={
                "book_value": "book_value",
                "end_user_revenue": "end_user_revenue",
                "circular_revenue": "circular_revenue",
                "circular_share": lambda a: (
                    MULTIPLE * a.circular_revenue / a.model.own_values[a.index]
                ),
                "shocked": "shocked",
                "failed": "failed",
            },
        )
        self.datacollector.collect(self)

    def step(self) -> None:
        """Advance one step: an investment step, or the shock that ends the run.

        An investment step runs:

        1. Firms earn end-user revenue.
        2. Buyers pay this step's purchase commitments.
        3. Firms are revalued.
        4. Firms invest, in random order.
        """
        if self.steps <= self.invest_steps:
            for firm in self.firms:
                firm.cash += MARGIN * firm.end_user_revenue
            self.pay_commitments()
            self.revalue()
            self.agents.shuffle_do("step")
        else:
            self.shock()
            self.running = False
        self.datacollector.collect(self)

    def invest(self, investor: Firm, target: Firm, amount: float) -> None:
        """Invest ``amount`` of ``investor``'s cash in new shares of ``target``.

        Shares are issued at ``target``'s current book value per share. In
        return, ``target`` commits to spend ``k * amount`` on ``investor``'s
        products, paid in equal parts over the next COMMITMENT_STEPS steps.
        """
        if amount <= 0.0 or target.share_price <= 0.0:
            return
        new_shares = amount / target.share_price
        investor.cash -= amount
        target.cash += amount
        target.total_shares += new_shares
        held = self.ownership.get_edge_data(investor, target, {"shares": 0.0})["shares"]
        self.ownership.add_edge(investor, target, shares=held + new_shares)
        if self.k > 0.0:
            self.commitments.add_edge(
                target,
                investor,
                per_step=self.k * amount / COMMITMENT_STEPS,
                steps_left=COMMITMENT_STEPS,
            )
        self.revalue()

    def pay_commitments(self) -> None:
        """Each buyer pays one step of each of its commitments.

        The seller keeps MARGIN of each payment as cash, like any revenue. A
        commitment's edge is removed once it is paid in full.
        """
        paid_off = []
        for buyer, seller, key, deal in self.commitments.edges(keys=True, data=True):
            buyer.cash -= deal["per_step"]
            seller.cash += MARGIN * deal["per_step"]
            deal["steps_left"] -= 1
            if deal["steps_left"] == 0:
                paid_off.append((buyer, seller, key))
        self.commitments.remove_edges_from(paid_off)

    def shock(self) -> None:
        """Turn on failures, then cut end-user revenue for some firms.

        Failure thresholds and costs are set from values just before the
        shock. Failures then cascade through stakes, as in EGJ, and through
        purchase commitments: a firm that fails stops buying, so the firms it
        bought from lose that revenue.
        """
        self.thresholds = self.threshold * self.valuation.market
        self.failure_costs = self.failure_cost * self.valuation.book
        hit = self.random.sample(self.firms, round(self.shock_share * len(self.firms))) #random selection of firm that gets a shock
        for firm in hit:
            firm.shock(self.shock_size)
        self.revalue()

    def cross_holdings(self) -> np.ndarray:
        """Return C, where ``C[i, j]`` is the fraction of firm j held by firm i."""
        shares = nx.to_numpy_array(self.ownership, nodelist=self.firms, weight="shares")
        return shares / np.array([firm.total_shares for firm in self.firms])

    def purchases(self) -> np.ndarray:
        """Return R, where ``R[i, j]`` is what firm j has committed to pay firm i per step.

        Parallel edges (several deals between one pair) are summed.
        """
        # Edges run buyer -> seller, so the graph's matrix is transposed.
        owed = nx.to_numpy_array(self.commitments, nodelist=self.firms, weight="per_step")
        return owed.T

    def revalue(self) -> None:
        """Solve firm values and store them in ``self.valuation``.

        A firm's own value is its cash plus MULTIPLE times its revenue per
        step. Revenue counts end-user revenue and purchase commitments alike,
        and a commitment counts from the step it is signed.
        """
        cash = np.array([firm.cash for firm in self.firms])
        revenue = np.array(
            [firm.end_user_revenue + firm.circular_revenue for firm in self.firms]
        )
        self.own_values = cash + MULTIPLE * revenue
        self.valuation = solve_values(
            self.cross_holdings(),
            self.own_values,
            np.array([firm.total_shares for firm in self.firms]),
            thresholds=self.thresholds,
            failure_costs=self.failure_costs,
            lost_purchases=MULTIPLE * self.purchases(),
        )


def concentration(values: np.ndarray) -> float:
    """Return the Herfindahl index of ``values``: 1/n if equal, 1 if one firm has all."""
    shares = values / values.sum()
    return float((shares**2).sum())
