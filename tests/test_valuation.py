"""Tests of valuation.py, on small cases worked out by hand.

The module is pure array math, so the tests need no agents or Mesa model.
"""

from __future__ import annotations

import unittest

import numpy as np

from valuation import Valuation, solve_values


class NoCrossHoldingsTest(unittest.TestCase):
    """Without cross-holdings, book and market values equal own values."""

    def test_book_and_market_equal_direct(self):
        direct = np.array([10.0, 20.0, 30.0])
        result = solve_values(np.zeros((3, 3)), direct, np.full(3, 100.0))
        np.testing.assert_allclose(result.book, direct)
        np.testing.assert_allclose(result.market, direct)

    def test_price_is_book_value_per_share(self):
        result = solve_values(
            np.zeros((2, 2)), np.array([10.0, 30.0]), np.array([100.0, 50.0])
        )
        np.testing.assert_allclose(result.price, [0.1, 0.6])

    def test_inflation_is_one(self):
        result = solve_values(np.zeros((2, 2)), np.array([5.0, 7.0]), np.ones(2))
        self.assertAlmostEqual(result.inflation, 1.0)

    def test_no_failures_or_waves(self):
        result = solve_values(np.zeros((2, 2)), np.array([5.0, 7.0]), np.ones(2))
        self.assertFalse(result.failed.any())
        self.assertEqual(result.waves, 0)


class CrossHoldingsTest(unittest.TestCase):
    """Two firms that each hold half of the other."""

    def setUp(self):
        self.C = np.array([[0.0, 0.5], [0.5, 0.0]])
        self.direct = np.array([10.0, 20.0])
        self.result = solve_values(self.C, self.direct, np.ones(2))

    def test_book_values_by_hand(self):
        """V1 = 10 + V2 / 2 and V2 = 20 + V1 / 2, so V1 = 80 / 3 and V2 = 100 / 3."""
        np.testing.assert_allclose(self.result.book, [80 / 3, 100 / 3])

    def test_market_values_by_hand(self):
        """Outside investors hold half of each firm."""
        np.testing.assert_allclose(self.result.market, [40 / 3, 50 / 3])

    def test_total_market_value_equals_total_direct_value(self):
        self.assertAlmostEqual(self.result.market.sum(), self.direct.sum())

    def test_inflation_by_hand(self):
        """Total book value is 60 and total market value is 30."""
        self.assertAlmostEqual(self.result.inflation, 2.0)


class AccountingIdentityTest(unittest.TestCase):
    """Total market value equals total own value after failures."""

    def test_identity_holds_for_random_networks(self):
        rng = np.random.default_rng(0)
        for _ in range(50):
            n = 6
            C = rng.uniform(0, 1, (n, n))
            np.fill_diagonal(C, 0.0)
            C *= rng.uniform(0.1, 0.9, n) / C.sum(axis=0)
            direct = rng.uniform(1, 100, n)
            result = solve_values(C, direct, np.ones(n))
            self.assertAlmostEqual(result.market.sum(), direct.sum(), places=8)

    def test_identity_holds_with_failures_and_debts(self):
        """Failure costs are lost, and cancelled debts only move value."""
        C = np.array([[0.0, 0.3, 0.0], [0.2, 0.0, 0.1], [0.0, 0.2, 0.0]])
        direct = np.array([50.0, 40.0, 30.0])
        owed = np.array([[0.0, 5.0, 0.0], [0.0, 0.0, 4.0], [3.0, 0.0, 0.0]])
        costs = np.array([10.0, 10.0, 10.0])
        result = solve_values(
            C,
            direct,
            np.ones(3),
            thresholds=np.array([0.0, 1000.0, 0.0]),
            failure_costs=costs,
            owed=owed,
        )
        lost = costs[result.failed].sum()
        self.assertAlmostEqual(result.market.sum(), direct.sum() - lost)


class FailureTest(unittest.TestCase):
    """Failures, failure costs, cancelled purchases, and waves."""

    def test_no_thresholds_means_no_failures(self):
        result = solve_values(
            np.zeros((2, 2)),
            np.array([-5.0, 1.0]),
            np.ones(2),
            failure_costs=np.array([3.0, 3.0]),
        )
        self.assertFalse(result.failed.any())
        self.assertEqual(result.waves, 0)

    def test_firm_below_threshold_fails_and_pays_its_cost(self):
        result = solve_values(
            np.zeros((2, 2)),
            np.array([5.0, 20.0]),
            np.ones(2),
            thresholds=np.array([8.0, 8.0]),
            failure_costs=np.array([8.0, 8.0]),
        )
        np.testing.assert_array_equal(result.failed, [True, False])
        np.testing.assert_allclose(result.market, [-3.0, 20.0])
        self.assertEqual(result.waves, 1)

    def test_firm_at_threshold_does_not_fail(self):
        """A firm fails only when its market value is strictly below its threshold."""
        result = solve_values(
            np.zeros((1, 1)),
            np.array([8.0]),
            np.ones(1),
            thresholds=np.array([8.0]),
            failure_costs=np.array([8.0]),
        )
        self.assertFalse(result.failed.any())

    def test_cascade_through_stakes_by_hand(self):
        """Firm 1 holds half of firm 0, and firm 0's failure brings down firm 1.

        Before failures, V0 = 5 and v0 = 2.5, below firm 0's threshold of 6, so
        firm 0 fails in the first wave. Its failure cost of 10 makes V0 = -5,
        so V1 = 10 + (-5) / 2 = 7.5, below firm 1's threshold of 10. Firm 1
        fails in the second wave.
        """
        C = np.array([[0.0, 0.0], [0.5, 0.0]])
        result = solve_values(
            C,
            np.array([5.0, 10.0]),
            np.ones(2),
            thresholds=np.array([6.0, 10.0]),
            failure_costs=np.array([10.0, 10.0]),
        )
        np.testing.assert_array_equal(result.failed, [True, True])
        self.assertEqual(result.waves, 2)

    def test_failed_buyer_cancels_its_purchases(self):
        """Firm 1 owes firm 0 an amount of 4. When firm 1 fails, firm 0 loses
        that amount, and firm 1 no longer owes it."""
        owed = np.array([[0.0, 4.0], [0.0, 0.0]])
        direct = np.array([20.0 + 4.0, 3.0 - 4.0])
        result = solve_values(
            np.zeros((2, 2)),
            direct,
            np.ones(2),
            thresholds=np.array([0.0, 0.0]),
            failure_costs=np.array([0.0, 1.0]),
            owed=owed,
        )
        np.testing.assert_array_equal(result.failed, [False, True])
        np.testing.assert_allclose(result.market, [20.0, 3.0 - 1.0])

    def test_failed_seller_keeps_what_it_is_owed(self):
        """Only a failed buyer's commitments are cancelled."""
        owed = np.array([[0.0, 4.0], [0.0, 0.0]])
        direct = np.array([-1.0 + 4.0, 30.0 - 4.0])
        result = solve_values(
            np.zeros((2, 2)),
            direct,
            np.ones(2),
            thresholds=np.array([5.0, 0.0]),
            failure_costs=np.array([1.0, 0.0]),
            owed=owed,
        )
        np.testing.assert_array_equal(result.failed, [True, False])
        np.testing.assert_allclose(result.market, [2.0, 26.0])

    def test_earlier_failures_stay_failed_and_add_no_waves(self):
        result = solve_values(
            np.zeros((2, 2)),
            np.array([50.0, 50.0]),
            np.ones(2),
            thresholds=np.array([1.0, 1.0]),
            failure_costs=np.array([5.0, 5.0]),
            failed=np.array([True, False]),
        )
        np.testing.assert_array_equal(result.failed, [True, False])
        np.testing.assert_allclose(result.market, [45.0, 50.0])
        self.assertEqual(result.waves, 0)

    def test_failed_argument_is_not_changed(self):
        failed = np.array([False, False])
        solve_values(
            np.zeros((2, 2)),
            np.array([1.0, 50.0]),
            np.ones(2),
            thresholds=np.array([5.0, 5.0]),
            failure_costs=np.zeros(2),
            failed=failed,
        )
        np.testing.assert_array_equal(failed, [False, False])


class ValuationTest(unittest.TestCase):
    """The result object."""

    def test_inflation_is_total_book_over_total_market(self):
        valuation = Valuation(
            book=np.array([6.0, 4.0]),
            market=np.array([3.0, 2.0]),
            price=np.ones(2),
            failed=np.zeros(2, dtype=bool),
            waves=0,
        )
        self.assertAlmostEqual(valuation.inflation, 2.0)
