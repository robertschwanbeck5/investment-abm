"""The economy: the model's schedule and every operation involving two agents."""

from __future__ import annotations

import networkx as nx
import numpy as np
from mesa import Model
from mesa.datacollection import DataCollector

from assets import Asset
from firms import Firm
from valuation import solve_values

# Starting parameters of assets and firms, calibrated to large AI firms, with one
# step a quarter and money in billions of US dollars. The report's
# Initialization appendix gives the sources.
MEAN_REVENUE = 74.0  # mean asset revenue per step at the start
REVENUE_SPREAD = 1.0  # standard deviation of log revenue across assets
REVENUE_MULTIPLE = 50.0  # asset value per unit of revenue per step
GROWTH = 0.03  # expected growth of asset revenue per step, continuously compounded
VOLATILITY = 0.04  # standard deviation of log asset revenue growth per step
START_CASH = 82.0  # each firm's cash and marketable securities at the start
ASSET_SHARES = 100.0  # shares each asset issues; a normalization
FIRM_SHARES = 100.0  # shares each firm issues, all held by outside investors at the start

# Other parameters, not yet calibrated.
MARGIN = 0.2  # share of end-user revenue kept as cash; the rest pays outside costs
COMMITMENT_STEPS = 10  # steps over which a purchase commitment is paid


class Economy(Model):
    """AI firms that invest in each other, then face a demand shock.

    One step is one quarter, a firm's reporting period, and money is in
    billions of US dollars. Steps 1 to
    ``invest_steps`` are the investment phase. The step after that
    is the shock: revenue falls for some assets and failures cascade. After
    the shock, firms carry on as before until step ``total_steps``. A failed
    firm stays failed and is frozen: it earns nothing, pays nothing, and does
    not invest or receive investment.

    Each firm starts with all shares of one asset of its own, and earns its
    share of the end-user revenue of the assets it holds. Holdings are a
    NetworkX graph over firms and assets:

    - ``asset_ownership``: an edge firm -> asset carries the ``shares`` the
      firm holds. Outside investors hold the rest.

    Firms are linked to each other by two more graphs over the same nodes, one
    for each half of a circular deal:

    - ``ownership``: an edge investor -> investee carries the ``shares`` the
      investor holds.
    - ``commitments``: an edge buyer -> seller for each purchase commitment,
      carrying ``per_step`` (payment per step) and ``steps_left``. One pair of
      firms can have several commitments, so it is a MultiDiGraph.

    Args:
        num_firms: Number of firms.
        k: Share of each investment the investee commits to spend on the
            investor's products. 0 is the baseline without circular investment.
        invest_steps: Length of the investment phase before the shock.
        total_steps: Step the run ends on.
        invest_prob: Chance that a firm invests in a given step.
        invest_share: Share of its cash a firm invests when it does.
        invest_by_value: Pick investment targets in proportion to book
            value. False picks them at random, the proposal's test rule.
        shock_size: Share of revenue each shocked asset loses.
        shock_share: Share of assets the shock hits, chosen at random. A firm
            holding any of them counts as shocked.
        threshold: A firm fails when its market value falls below this share
            of its market value just before the shock. A firm that fails
            loses that threshold value, as in EGJ's simulations.
        seed: Random seed.
    """

    def __init__(
        self,
        num_firms: int = 10,
        k: float = 0.5,
        *,
        invest_steps: int = 50,
        total_steps: int = 100,
        invest_prob: float = 0.2,
        invest_share: float = 0.1,
        invest_by_value: bool = True,
        shock_size: float = 0.8,
        shock_share: float = 0.3,
        threshold: float = 0.8,
        seed: int | None = None,
    ) -> None:
        super().__init__(rng=seed)
        self.k = k
        self.invest_steps = invest_steps
        self.total_steps = total_steps
        self.invest_prob = invest_prob
        self.invest_share = invest_share
        self.invest_by_value = invest_by_value
        self.shock_size = shock_size
        self.shock_share = shock_share
        self.threshold = threshold

        self.firms = tuple(
            Firm(self, i, cash=START_CASH, total_shares=FIRM_SHARES)
            for i in range(num_firms)
        )
        # Revenue is lognormal across assets, with mean MEAN_REVENUE.
        revenues = MEAN_REVENUE * self.rng.lognormal(
            -0.5 * REVENUE_SPREAD**2, REVENUE_SPREAD, num_firms
        )
        self.assets = tuple(
            Asset(
                self,
                revenue,
                revenue_multiple=REVENUE_MULTIPLE,
                growth=GROWTH,
                volatility=VOLATILITY,
                total_shares=ASSET_SHARES,
            )
            for revenue in revenues
        )
        self.asset_ownership = nx.DiGraph()
        self.asset_ownership.add_nodes_from(self.firms + self.assets)
        for firm, asset in zip(self.firms, self.assets):
            self.asset_ownership.add_edge(firm, asset, shares=asset.total_shares)
        self.ownership = nx.DiGraph()
        self.ownership.add_nodes_from(self.firms)
        self.commitments = nx.MultiDiGraph()
        self.commitments.add_nodes_from(self.firms)
        # Failures are off until the shock sets these.
        self.thresholds: np.ndarray | None = None
        self.failure_costs: np.ndarray | None = None
        self.waves = 0  # cascade rounds so far, across all steps
        self.revalue()

        self.datacollector = DataCollector(
            model_reporters={
                "book_value": lambda m: m.valuation.book.sum(),
                "market_value": lambda m: m.valuation.market.sum(),
                "inflation": lambda m: m.valuation.inflation,
                "circular_share": lambda m: m.owed().sum() / m.own_values.sum(),
                "concentration": lambda m: concentration(m.valuation.book),
                # EGJ's c: average share held by firms
                "integration": lambda m: m.cross_holdings().sum(axis=0).mean(),
                # EGJ's d: average number of firm holders
                "diversification": lambda m: (
                    m.ownership.number_of_edges() / m.ownership.number_of_nodes()
                ),
                "failures": lambda m: int(m.valuation.failed.sum()),
                "contagion_failures": lambda m: sum(
                    firm.failed and not firm.shocked for firm in m.firms
                ),
                "waves": "waves",
            },
            agenttype_reporters={
                Firm: {
                    "book_value": "book_value",
                    "asset_revenue": "asset_revenue",
                    "circular_revenue": "circular_revenue",
                    "circular_share": lambda a: a.owed_to / a.model.own_values[a.index],
                    "shocked": "shocked",
                    "failed": "failed",
                },
            },
        )
        self.datacollector.collect(self)

    def step(self) -> None:
        """Advance one step: the shock at ``invest_steps + 1``, else an investment step.

        An investment step runs:

        1. Asset revenue moves one step along its geometric Brownian motion.
        2. Firms earn their share of asset revenue.  each firm adds 20% of its customer revenue to cash(MARGINl the other 80% is assumed to pay costs)
        3. Buyers pay this step's purchase commitments. (buyer pays per_step and seller keeps 20%, edge is deleted after 10 payments)
        4. Firms are revalued.
        5. Firms invest, in random order. (20% chance of putting 10% of its cash into a random other firm. investee issues shares at book value per share and receives the cash. if k>0, creats commitment edge from investee to investor is added, then revalue )
        """
        if self.steps == self.invest_steps + 1:
            self.shock()
        else:
            self.agents_by_type[Asset].do("step")
            for firm in self.firms:
                if not firm.failed:
                    firm.cash += MARGIN * firm.asset_revenue
            self.pay_commitments()
            self.revalue()
            self.agents_by_type[Firm].shuffle_do("step")
        if self.steps >= self.total_steps:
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

        The payment moves cash from the buyer to the seller in full, and what
        the buyer still owes the seller shrinks by the same amount, so neither
        firm's value changes. A commitment's edge is removed once it is paid
        in full, or once its buyer has failed. Valuation already counts a failed
        buyer's commitments as cancelled, so removing them changes no value.
        """
        paid_off = []
        for buyer, seller, key, deal in self.commitments.edges(keys=True, data=True):
            if buyer.failed:
                paid_off.append((buyer, seller, key))
                continue
            buyer.cash -= deal["per_step"]
            seller.cash += deal["per_step"]
            deal["steps_left"] -= 1
            if deal["steps_left"] == 0:
                paid_off.append((buyer, seller, key))
        self.commitments.remove_edges_from(paid_off)

    def shock(self) -> None:
        """Turn on failures, then cut revenue for some assets.

        Failure thresholds are set from market values just before the shock,
        and a firm that fails loses its threshold value (EGJ's beta = v_min).
        Failures then cascade through stakes, as in EGJ, and through purchase
        commitments: a firm that fails cancels its purchases, so the firms it
        bought from lose what it still owed them.
        """
        self.thresholds = self.threshold * self.valuation.market
        self.failure_costs = self.thresholds  # EGJ: failing firms lose threshold value
        hit = self.random.sample(self.assets, round(self.shock_share * len(self.assets))) #random selection of assets that get a shock
        for asset in hit:
            asset.shock(self.shock_size)
            for firm in self.asset_ownership.predecessors(asset):
                firm.shocked = True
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

    def owed(self) -> np.ndarray:
        """Return O, where ``O[i, j]`` is what firm j still owes firm i.

        A commitment still owes ``per_step`` for each of its ``steps_left``.
        Parallel edges (several deals between one pair) are summed.
        """
        owed = np.zeros((len(self.firms), len(self.firms)))
        for buyer, seller, deal in self.commitments.edges(data=True):
            owed[seller.index, buyer.index] += deal["per_step"] * deal["steps_left"]
        return owed

    def revalue(self) -> None:
        """Solve firm values and store them in ``self.valuation``.

        A firm's own value is its cash, plus the value of its asset holdings,
        plus what other firms still owe it, minus what it still owes them. A
        purchase commitment counts on both sides, so signing one leaves total
        value unchanged, and each payment shrinks both sides.
        """
        cash = np.array([firm.cash for firm in self.firms])
        assets = np.array([firm.asset_value for firm in self.firms])
        owed = self.owed()
        self.own_values = (
            cash
            + assets
            + owed.sum(axis=1)  # owed to the firm
            - owed.sum(axis=0)  # owed by the firm
        )
        self.valuation = solve_values(
            self.cross_holdings(),
            self.own_values,
            np.array([firm.total_shares for firm in self.firms]),
            thresholds=self.thresholds,
            failure_costs=self.failure_costs,
            owed=owed,
            # Once failures are on, failed firms stay failed.
            failed=self.valuation.failed if self.thresholds is not None else None,
        )
        self.waves += self.valuation.waves


def concentration(values: np.ndarray) -> float:
    """Return the Herfindahl index of ``values``: 1/n if equal, 1 if one firm has all."""
    shares = values / values.sum()
    return float((shares**2).sum())
