"""Tests of firms.py.

The tests use a small stand-in for the economy, built on a bare Mesa model, so
they still run when model.py does not. The stand-in holds only what a firm
reads from its model: the graph of asset holdings, the purchase commitments,
the valuation, the investment parameters, and a record of investments.
"""

from __future__ import annotations

import unittest

import networkx as nx
import numpy as np
from mesa import Model

from assets import Asset
from firms import Firm
from valuation import solve_values


class StandInEconomy(Model):
    """A bare Mesa model with the attributes that a firm reads.

    Args:
        num_firms: Number of firms, each starting with all of one asset.
        invest_prob: Chance that a firm invests in a step.
        invest_share: Share of its cash that a firm invests.
        invest_by_value: Whether targets are chosen in proportion to book value.
        seed: Seed of the random number generators.
    """

    def __init__(
        self,
        num_firms: int = 3,
        invest_prob: float = 1.0,
        invest_share: float = 0.1,
        invest_by_value: bool = True,
        seed: int = 0,
    ) -> None:
        super().__init__(rng=seed)
        self.invest_prob = invest_prob
        self.invest_share = invest_share
        self.invest_by_value = invest_by_value
        self.firms = tuple(
            Firm(self, i, cash=100.0, total_shares=100.0) for i in range(num_firms)
        )
        self.assets = tuple(
            Asset(
                self,
                10.0 * (i + 1),
                revenue_multiple=50.0,
                growth=0.0,
                volatility=0.0,
                total_shares=100.0,
            )
            for i in range(num_firms)
        )
        self.asset_ownership = nx.DiGraph()
        for firm, asset in zip(self.firms, self.assets):
            self.asset_ownership.add_edge(firm, asset, shares=100.0)
        self.commitments = nx.MultiDiGraph()
        self.commitments.add_nodes_from(self.firms)
        self.investments: list[tuple[Firm, Firm, float]] = []
        self.set_values(np.full(num_firms, 100.0))

    def set_values(
        self, book: np.ndarray, failed: np.ndarray | None = None
    ) -> None:
        """Store a valuation with the given book values and failures.

        Args:
            book: Book value of each firm, with no cross-holdings.
            failed: Firms that have failed, or None for none.
        """
        n = len(self.firms)
        self.valuation = solve_values(
            np.zeros((n, n)),
            book,
            np.full(n, 100.0),
            thresholds=np.full(n, -np.inf),
            failure_costs=np.zeros(n),
            failed=failed,
        )

    def owed(self) -> np.ndarray:
        """Return O, where O[i, j] is what firm j still owes firm i."""
        n = len(self.firms)
        owed = np.zeros((n, n))
        for buyer, seller, deal in self.commitments.edges(data=True):
            owed[seller.index, buyer.index] += deal["per_step"] * deal["steps_left"]
        return owed

    def invest(self, investor: Firm, target: Firm, amount: float) -> None:
        """Record an investment instead of making it."""
        self.investments.append((investor, target, amount))


class HoldingsTest(unittest.TestCase):
    def setUp(self):
        self.model = StandInEconomy()
        self.firm = self.model.firms[0]

    def test_firm_earns_revenue_of_its_own_asset(self):
        self.assertAlmostEqual(self.firm.asset_revenue, 10.0)

    def test_asset_value_is_shares_times_price(self):
        """The firm holds all 100 shares of an asset worth 50 * 10 = 500."""
        self.assertAlmostEqual(self.firm.asset_value, 500.0)

    def test_partial_holdings_earn_their_fraction(self):
        """Holding a quarter of asset 1, with revenue 20, adds 5 to revenue and
        250 to asset value."""
        self.model.asset_ownership.add_edge(self.firm, self.model.assets[1], shares=25.0)
        self.assertAlmostEqual(self.firm.asset_revenue, 15.0)
        self.assertAlmostEqual(self.firm.asset_value, 750.0)


class CommitmentsTest(unittest.TestCase):
    def setUp(self):
        self.model = StandInEconomy()
        self.buyer, self.seller = self.model.firms[1], self.model.firms[0]
        self.model.commitments.add_edge(
            self.buyer, self.seller, per_step=2.0, steps_left=5
        )
        self.model.commitments.add_edge(
            self.buyer, self.seller, per_step=1.0, steps_left=3
        )

    def test_circular_revenue_sums_payments_per_step(self):
        self.assertAlmostEqual(self.seller.circular_revenue, 3.0)
        self.assertAlmostEqual(self.buyer.circular_revenue, 0.0)

    def test_owed_to_and_owed_by_sum_payments_left(self):
        """The buyer still owes 2 * 5 + 1 * 3 = 13."""
        self.assertAlmostEqual(self.seller.owed_to, 13.0)
        self.assertAlmostEqual(self.buyer.owed_by, 13.0)
        self.assertAlmostEqual(self.seller.owed_by, 0.0)


class ValuationPropertiesTest(unittest.TestCase):
    def test_properties_read_the_model_valuation(self):
        model = StandInEconomy()
        model.set_values(np.array([100.0, 200.0, 300.0]), failed=np.array([False, True, False]))
        firm = model.firms[1]
        self.assertAlmostEqual(firm.book_value, 200.0)
        self.assertAlmostEqual(firm.share_price, 2.0)
        self.assertTrue(firm.failed)
        self.assertFalse(model.firms[0].failed)


class StepTest(unittest.TestCase):
    def test_no_investment_when_probability_is_zero(self):
        model = StandInEconomy(invest_prob=0.0)
        for firm in model.firms:
            firm.step()
        self.assertEqual(model.investments, [])

    def test_firm_invests_share_of_its_cash_in_another_firm(self):
        model = StandInEconomy(invest_share=0.25)
        firm = model.firms[0]
        firm.step()
        [(investor, target, amount)] = model.investments
        self.assertIs(investor, firm)
        self.assertIsNot(target, firm)
        self.assertAlmostEqual(amount, 25.0)

    def test_failed_firm_does_not_invest(self):
        model = StandInEconomy()
        model.set_values(np.full(3, 100.0), failed=np.array([True, False, False]))
        model.firms[0].step()
        self.assertEqual(model.investments, [])

    def test_failed_firm_receives_no_investment(self):
        model = StandInEconomy()
        model.set_values(np.full(3, 100.0), failed=np.array([False, True, False]))
        for _ in range(50):
            model.firms[0].step()
        targets = {target for _, target, _ in model.investments}
        self.assertEqual(targets, {model.firms[2]})

    def test_no_investment_when_every_other_firm_has_failed(self):
        model = StandInEconomy()
        model.set_values(np.full(3, 100.0), failed=np.array([False, True, True]))
        model.firms[0].step()
        self.assertEqual(model.investments, [])

    def test_targets_chosen_in_proportion_to_book_value(self):
        """Firm 2 is worth nine times firm 1, so it should receive about 90%
        of firm 0's investments."""
        model = StandInEconomy(seed=1)
        model.set_values(np.array([100.0, 10.0, 90.0]))
        for _ in range(2000):
            model.firms[0].step()
        share = np.mean([target is model.firms[2] for _, target, _ in model.investments])
        self.assertAlmostEqual(share, 0.9, delta=0.03)

    def test_targets_chosen_at_random_ignore_book_value(self):
        model = StandInEconomy(invest_by_value=False, seed=1)
        model.set_values(np.array([100.0, 10.0, 90.0]))
        for _ in range(2000):
            model.firms[0].step()
        share = np.mean([target is model.firms[2] for _, target, _ in model.investments])
        self.assertAlmostEqual(share, 0.5, delta=0.04)
