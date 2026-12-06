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
VALUATIONS = ("recurring", "contracted")  # ways to value purchase commitments


class Economy(Model):
    """AI firms that invest in each other, then face a demand shock.

    Steps 1 to ``invest_steps`` are the investment phase. The step after that
    is the shock: end-user revenue falls for some firms, failures cascade, and
    the run ends.

    Every investment comes with spending: the investee commits to spend
    ``spend`` times the amount invested on products, in equal parts over the
    next COMMITMENT_STEPS steps. A share ``k`` of that spending buys the
    investor's products, which makes the deal circular; the rest goes to
    suppliers outside the network. With ``spend`` fixed, ``k`` changes who is
    paid, not how much is spent.

    Firms are linked by two NetworkX graphs over the same nodes, one for each
    half of a circular deal:

    - ``ownership``: an edge investor -> investee carries the ``shares`` the
      investor holds.
    - ``commitments``: an edge buyer -> seller for each purchase commitment
      between firms, carrying ``per_step`` (payment per step) and
      ``steps_left``. One pair of firms can have several commitments, so it
      is a MultiDiGraph.

    Purchases from suppliers outside the network are kept in
    ``outside_purchases``, one dict per commitment with ``buyer``,
    ``per_step`` and ``steps_left``.

    Args:
        num_firms: Number of firms.
        k: Share of the investee's spending that buys the investor's
            products. 0 is the baseline: the same spending, none of it
            circular.
        spend: Spending committed per unit invested.
        commitment_valuation: How purchase commitments enter firm values.
            ``"recurring"`` values a commitment like end-user revenue, at
            MULTIPLE times its payment per step until the last payment, and
            the buyer books nothing for what it owes. ``"contracted"`` values
            only the payments still due, discounted at 1 / MULTIPLE per step
            (the rate at which MULTIPLE is the value of revenue that never
            ends), and the buyer books the same amount as a liability, for
            purchases from firms and from outside suppliers alike.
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
        spend: float = 1.0,
        commitment_valuation: str = "recurring",
        invest_steps: int = 50,
        invest_prob: float = 0.2,
        invest_share: float = 0.1,
        shock_size: float = 0.8,
        shock_share: float = 0.3,
        threshold: float = 0.8,
        failure_cost: float = 0.3,
        seed: int | None = None,
    ) -> None:
        if commitment_valuation not in VALUATIONS:
            raise ValueError(f"commitment_valuation must be one of {VALUATIONS}")
        super().__init__(rng=seed)
        self.k = k
        self.spend = spend
        self.commitment_valuation = commitment_valuation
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
        self.outside_purchases: list[dict] = []
        # Failures are off until the shock sets these.
        self.thresholds: np.ndarray | None = None
        self.failure_costs: np.ndarray | None = None
        self.revalue()

        self.datacollector = DataCollector(
            model_reporters={
                "book_value": lambda m: m.valuation.book.sum(),
                "market_value": lambda m: m.valuation.market.sum(),
                "inflation": lambda m: m.valuation.inflation,
                "circular_share": lambda m: m.circular_values.sum() / m.own_values.sum(),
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
                    a.model.circular_values[a.index] / a.model.own_values[a.index]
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

        Steps after the shock do nothing, so a caller that steps past the end
        (the dashboard does, with a render interval above 1) can't shock twice.
        """
        if not self.running:
            return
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
        return, ``target`` commits to spend ``spend * amount`` on products,
        paid in equal parts over the next COMMITMENT_STEPS steps: a share
        ``k`` of it on ``investor``'s products, the rest outside the network.
        """
        if amount <= 0.0 or target.share_price <= 0.0:
            return
        new_shares = amount / target.share_price
        investor.cash -= amount
        target.cash += amount
        target.total_shares += new_shares
        held = self.ownership.get_edge_data(investor, target, {"shares": 0.0})["shares"]
        self.ownership.add_edge(investor, target, shares=held + new_shares)
        per_step = self.spend * amount / COMMITMENT_STEPS
        if self.k > 0.0 and per_step > 0.0:
            self.commitments.add_edge(
                target,
                investor,
                per_step=self.k * per_step,
                steps_left=COMMITMENT_STEPS,
            )
        if self.k < 1.0 and per_step > 0.0:
            self.outside_purchases.append(
                {
                    "buyer": target,
                    "per_step": (1.0 - self.k) * per_step,
                    "steps_left": COMMITMENT_STEPS,
                }
            )
        self.revalue()

    def pay_commitments(self) -> None:
        """Each buyer pays one step of each of its commitments.

        A seller keeps MARGIN of each payment as cash, like any revenue.
        Payments to outside suppliers leave the network. A commitment is
        removed once it is paid in full.
        """
        paid_off = []
        for buyer, seller, key, deal in self.commitments.edges(keys=True, data=True):
            buyer.cash -= deal["per_step"]
            seller.cash += MARGIN * deal["per_step"]
            deal["steps_left"] -= 1
            if deal["steps_left"] == 0:
                paid_off.append((buyer, seller, key))
        self.commitments.remove_edges_from(paid_off)
        for deal in self.outside_purchases:
            deal["buyer"].cash -= deal["per_step"]
            deal["steps_left"] -= 1
        self.outside_purchases = [
            deal for deal in self.outside_purchases if deal["steps_left"] > 0
        ]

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

    def commitment_value(self, per_step: float, steps_left: int) -> float:
        """Return the value of a commitment, under ``commitment_valuation``."""
        if self.commitment_valuation == "recurring":
            return MULTIPLE * per_step
        rate = 1.0 / MULTIPLE
        return per_step * (1.0 - (1.0 + rate) ** -steps_left) / rate

    def revalue(self) -> None:
        """Solve firm values and store them in ``self.valuation``.

        A firm's own value is its cash, plus MULTIPLE times its end-user
        revenue per step, plus the value of the commitments other firms owe
        it, minus (under contracted valuation) the value of the commitments
        it owes. A commitment counts from the step it is signed. A firm that
        fails stops buying, so its sellers lose the value of what it still
        owed them; its own commitments stay on its books.
        """
        n = len(self.firms)
        lost = np.zeros((n, n))  # lost[i, j]: value firm i loses if firm j fails
        owed = np.zeros(n)
        books_owed = self.commitment_valuation == "contracted"
        for buyer, seller, deal in self.commitments.edges(data=True):
            value = self.commitment_value(deal["per_step"], deal["steps_left"])
            lost[seller.index, buyer.index] += value
            if books_owed:
                owed[buyer.index] += value
        if books_owed:
            for deal in self.outside_purchases:
                owed[deal["buyer"].index] += self.commitment_value(
                    deal["per_step"], deal["steps_left"]
                )
        cash = np.array([firm.cash for firm in self.firms])
        end_user = np.array([firm.end_user_revenue for firm in self.firms])
        self.circular_values = lost.sum(axis=1)
        self.commitments_owed = owed
        self.own_values = cash + MULTIPLE * end_user + self.circular_values - owed
        self.valuation = solve_values(
            self.cross_holdings(),
            self.own_values,
            np.array([firm.total_shares for firm in self.firms]),
            thresholds=self.thresholds,
            failure_costs=self.failure_costs,
            lost_purchases=lost,
        )


def concentration(values: np.ndarray) -> float:
    """Return the Herfindahl index of ``values``: 1/n if equal, 1 if one firm has all."""
    shares = values / values.sum()
    return float((shares**2).sum())
