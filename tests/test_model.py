"""Tests of model.py, in the full economy.

Most tests use a small economy, with few firms and short phases, so that they
run quickly. The tests check the starting state, the schedule, investment and
purchase commitments, the shock, failures, the accounting identity of Elliott,
Golub, and Jackson (2014), and reproducibility from a seed.
"""

from __future__ import annotations

import unittest

import numpy as np

from model import (
    ASSET_SHARES,
    COMMITMENT_STEPS,
    FIRM_SHARES,
    MARGIN,
    START_CASH,
    Economy,
    concentration,
)


def small_economy(**overrides: float) -> Economy:
    """Return a small economy for quick tests.

    Args:
        **overrides: Values that replace the defaults of the economy's
            arguments.

    Returns:
        The economy.
    """
    arguments = {"num_firms": 5, "invest_steps": 10, "total_steps": 20, "seed": 1}
    arguments.update(overrides)
    return Economy(**arguments)


def total_direct_value(economy: Economy) -> float:
    """Return the economy's total cash plus total asset value.

    Args:
        economy: The economy.

    Returns:
        The total.
    """
    return sum(firm.cash + firm.asset_value for firm in economy.firms)


def failure_costs_paid(economy: Economy) -> float:
    """Return the total failure cost of the firms that have failed.

    Args:
        economy: The economy.

    Returns:
        The total, which is 0 before the shock.
    """
    if economy.failure_costs is None:
        return 0.0
    return float(economy.failure_costs[economy.valuation.failed].sum())


class StartTest(unittest.TestCase):
    def setUp(self):
        self.economy = small_economy()

    def test_one_firm_and_one_asset_each(self):
        self.assertEqual(len(self.economy.firms), 5)
        self.assertEqual(len(self.economy.assets), 5)

    def test_each_firm_holds_all_of_its_own_asset(self):
        for firm, asset in zip(self.economy.firms, self.economy.assets):
            [(_, held, shares)] = self.economy.asset_ownership.out_edges(firm, data="shares")
            self.assertIs(held, asset)
            self.assertEqual(shares, ASSET_SHARES)

    def test_firms_start_with_cash_and_shares(self):
        for firm in self.economy.firms:
            self.assertEqual(firm.cash, START_CASH)
            self.assertEqual(firm.total_shares, FIRM_SHARES)

    def test_no_stakes_commitments_or_failures(self):
        self.assertEqual(self.economy.ownership.number_of_edges(), 0)
        self.assertEqual(self.economy.commitments.number_of_edges(), 0)
        self.assertIsNone(self.economy.thresholds)
        self.assertFalse(self.economy.valuation.failed.any())

    def test_book_equals_market_with_no_stakes(self):
        np.testing.assert_allclose(
            self.economy.valuation.book, self.economy.valuation.market
        )

    def test_data_collected_at_start(self):
        data = self.economy.datacollector.get_model_vars_dataframe()
        self.assertEqual(len(data), 1)


class InvestTest(unittest.TestCase):
    def setUp(self):
        self.economy = small_economy(k=0.5)
        self.investor, self.target = self.economy.firms[0], self.economy.firms[1]
        self.price = self.target.share_price
        self.economy.invest(self.investor, self.target, 10.0)

    def test_cash_moves_from_investor_to_target(self):
        self.assertAlmostEqual(self.investor.cash, START_CASH - 10.0)
        self.assertAlmostEqual(self.target.cash, START_CASH + 10.0)

    def test_new_shares_issued_at_book_value_per_share(self):
        new_shares = 10.0 / self.price
        self.assertAlmostEqual(self.target.total_shares, FIRM_SHARES + new_shares)
        shares = self.economy.ownership.edges[self.investor, self.target]["shares"]
        self.assertAlmostEqual(shares, new_shares)

    def test_target_commits_k_times_amount_over_commitment_steps(self):
        [(buyer, seller, deal)] = self.economy.commitments.edges(data=True)
        self.assertIs(buyer, self.target)
        self.assertIs(seller, self.investor)
        self.assertAlmostEqual(deal["per_step"], 0.5 * 10.0 / COMMITMENT_STEPS)
        self.assertEqual(deal["steps_left"], COMMITMENT_STEPS)

    def test_target_own_value_rises_by_one_minus_k_times_amount(self):
        """The target gains 10 in cash and owes 5 in purchases."""
        before = small_economy(k=0.5)
        before_own = before.own_values[1]
        self.assertAlmostEqual(self.economy.own_values[1] - before_own, 5.0)

    def test_second_investment_adds_to_stake(self):
        first = self.economy.ownership.edges[self.investor, self.target]["shares"]
        price = self.target.share_price
        self.economy.invest(self.investor, self.target, 5.0)
        shares = self.economy.ownership.edges[self.investor, self.target]["shares"]
        self.assertAlmostEqual(shares, first + 5.0 / price)

    def test_no_commitment_when_k_is_zero(self):
        economy = small_economy(k=0.0)
        economy.invest(economy.firms[0], economy.firms[1], 10.0)
        self.assertEqual(economy.commitments.number_of_edges(), 0)

    def test_zero_amount_changes_nothing(self):
        economy = small_economy()
        economy.invest(economy.firms[0], economy.firms[1], 0.0)
        self.assertEqual(economy.ownership.number_of_edges(), 0)
        self.assertEqual(economy.firms[0].cash, START_CASH)


class PayCommitmentsTest(unittest.TestCase):
    def setUp(self):
        self.economy = small_economy(k=1.0)
        self.seller, self.buyer = self.economy.firms[0], self.economy.firms[1]
        self.economy.invest(self.seller, self.buyer, 20.0)

    def test_payment_moves_one_installment(self):
        seller_cash, buyer_cash = self.seller.cash, self.buyer.cash
        self.economy.pay_commitments()
        self.assertAlmostEqual(self.seller.cash, seller_cash + 2.0)
        self.assertAlmostEqual(self.buyer.cash, buyer_cash - 2.0)

    def test_payment_leaves_own_values_unchanged(self):
        """Cash and what is still owed change by the same amount."""
        before = self.economy.own_values.copy()
        self.economy.pay_commitments()
        self.economy.revalue()
        np.testing.assert_allclose(self.economy.own_values, before)

    def test_commitment_removed_after_last_installment(self):
        for _ in range(COMMITMENT_STEPS - 1):
            self.economy.pay_commitments()
        self.assertEqual(self.economy.commitments.number_of_edges(), 1)
        self.economy.pay_commitments()
        self.assertEqual(self.economy.commitments.number_of_edges(), 0)

    def test_owed_matrix_records_what_is_left(self):
        """The buyer owes 20 in 10 installments of 2, and 18 after one payment."""
        self.assertAlmostEqual(self.economy.owed()[0, 1], 20.0)
        self.economy.pay_commitments()
        self.assertAlmostEqual(self.economy.owed()[0, 1], 18.0)

    def test_purchases_matrix_records_payment_per_step(self):
        self.assertAlmostEqual(self.economy.purchases()[0, 1], 2.0)


class InvestmentStepTest(unittest.TestCase):
    def test_firms_keep_margin_of_asset_revenue(self):
        """With no investment and no commitments, cash grows by the margin on
        revenue after the assets step."""
        economy = small_economy(invest_prob=0.0)
        cash = [firm.cash for firm in economy.firms]
        economy.step()
        for firm, before in zip(economy.firms, cash):
            self.assertAlmostEqual(firm.cash, before + MARGIN * firm.asset_revenue)

    def test_no_failures_during_investment_phase(self):
        economy = small_economy(invest_prob=1.0, invest_share=0.5)
        for _ in range(economy.invest_steps):
            economy.step()
            self.assertFalse(economy.valuation.failed.any())

    def test_cross_holdings_keep_outside_investors(self):
        """Every firm keeps some outside investors, so columns of C sum to less than 1."""
        economy = small_economy(invest_prob=1.0, invest_share=0.5)
        for _ in range(economy.invest_steps):
            economy.step()
        self.assertTrue((economy.cross_holdings().sum(axis=0) < 1.0).all())


class ShockTest(unittest.TestCase):
    def setUp(self):
        self.economy = small_economy(shock_share=0.4, shock_size=0.5, threshold=0.9)
        for _ in range(self.economy.invest_steps):
            self.economy.step()
        self.market_before = self.economy.valuation.market.copy()
        self.revenue_before = [asset.revenue for asset in self.economy.assets]
        self.cash_before = [firm.cash for firm in self.economy.firms]
        self.economy.step()

    def test_thresholds_and_costs_set_from_market_values_before_shock(self):
        np.testing.assert_allclose(self.economy.thresholds, 0.9 * self.market_before)
        np.testing.assert_allclose(self.economy.failure_costs, self.economy.thresholds)

    def test_shock_hits_share_of_assets(self):
        """A share of 0.4 of 5 assets is 2 assets, which lose half their revenue."""
        ratios = [
            asset.revenue / before
            for asset, before in zip(self.economy.assets, self.revenue_before)
        ]
        self.assertEqual(sorted(np.round(ratios, 12)), [0.5, 0.5, 1.0, 1.0, 1.0])

    def test_holders_of_hit_assets_are_shocked(self):
        for firm, asset, before in zip(
            self.economy.firms, self.economy.assets, self.revenue_before
        ):
            self.assertEqual(firm.shocked, asset.revenue < before)

    def test_no_revenue_or_payments_during_shock_step(self):
        self.assertEqual([firm.cash for firm in self.economy.firms], self.cash_before)


class FailureTest(unittest.TestCase):
    def test_failed_firms_stay_failed(self):
        economy = small_economy(shock_size=1.0, shock_share=1.0)
        failed = None
        while economy.running:
            economy.step()
            if failed is not None:
                self.assertTrue(economy.valuation.failed[failed].all())
            failed = economy.valuation.failed.copy()

    def test_full_shock_fails_firms(self):
        """Losing all revenue of every asset drops every firm far below 0.9 of its
        value, since asset value is most of each firm's value."""
        economy = small_economy(shock_size=1.0, shock_share=1.0)
        for _ in range(economy.invest_steps + 1):
            economy.step()
        self.assertTrue(economy.valuation.failed.all())
        self.assertGreaterEqual(economy.waves, 1)

    def test_failed_firm_earns_and_pays_nothing(self):
        economy = small_economy(shock_size=1.0, shock_share=1.0, k=0.0)
        for _ in range(economy.invest_steps + 1):
            economy.step()
        cash = [firm.cash for firm in economy.firms]
        economy.step()
        self.assertEqual([firm.cash for firm in economy.firms], cash)

    def test_no_shock_no_failures(self):
        economy = small_economy(shock_size=0.0)
        economy.run_model()
        self.assertFalse(economy.valuation.failed.any())


class AccountingIdentityTest(unittest.TestCase):
    """Total market value equals total cash and asset value, less failure costs."""

    def test_identity_holds_at_every_step(self):
        for seed in range(3):
            economy = small_economy(seed=seed, invest_prob=0.5, invest_share=0.3)
            while economy.running:
                economy.step()
                self.assertAlmostEqual(
                    economy.valuation.market.sum(),
                    total_direct_value(economy) - failure_costs_paid(economy),
                    places=6,
                )


class RunTest(unittest.TestCase):
    def test_run_stops_at_total_steps(self):
        economy = small_economy()
        economy.run_model()
        self.assertEqual(economy.steps, economy.total_steps)
        data = economy.datacollector.get_model_vars_dataframe()
        self.assertEqual(len(data), economy.total_steps + 1)

    def test_same_seed_gives_same_run(self):
        first, second = small_economy(seed=5), small_economy(seed=5)
        first.run_model()
        second.run_model()
        np.testing.assert_array_equal(
            first.datacollector.get_model_vars_dataframe().to_numpy(),
            second.datacollector.get_model_vars_dataframe().to_numpy(),
        )

    def test_different_seeds_give_different_runs(self):
        first, second = small_economy(seed=5), small_economy(seed=6)
        first.run_model()
        second.run_model()
        self.assertNotEqual(
            first.valuation.market.sum(), second.valuation.market.sum()
        )


class ConcentrationTest(unittest.TestCase):
    def test_equal_values_give_one_over_n(self):
        self.assertAlmostEqual(concentration(np.full(4, 3.0)), 0.25)

    def test_one_firm_with_all_value_gives_one(self):
        self.assertAlmostEqual(concentration(np.array([5.0, 0.0, 0.0])), 1.0)
