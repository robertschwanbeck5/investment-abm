"""Tests of assets.py.

The tests use a bare Mesa model rather than an `Economy`, so they still run
when model.py does not.
"""

from __future__ import annotations

import math
import unittest

import numpy as np
from mesa import Model

from assets import Asset


def make_asset(seed: int = 0, **overrides: float) -> Asset:
    """Return an asset in a bare Mesa model.

    Args:
        seed: Seed of the model's random number generator.
        **overrides: Values that replace the defaults of the asset's arguments.

    Returns:
        The asset.
    """
    arguments = {
        "revenue": 10.0,
        "revenue_multiple": 50.0,
        "growth": 0.03,
        "volatility": 0.04,
        "total_shares": 100.0,
    }
    arguments.update(overrides)
    return Asset(Model(rng=seed), **arguments)


class SharePriceTest(unittest.TestCase):
    def test_share_price_is_multiple_times_revenue_per_share(self):
        """An asset with revenue 10 and multiple 50 is worth 500, or 5 a share."""
        self.assertAlmostEqual(make_asset().share_price, 5.0)

    def test_share_price_follows_revenue(self):
        asset = make_asset()
        asset.revenue = 20.0
        self.assertAlmostEqual(asset.share_price, 10.0)


class StepTest(unittest.TestCase):
    def test_step_follows_geometric_brownian_motion(self):
        """The step multiplies revenue by exp(g - sigma^2 / 2 + sigma z).

        A second generator with the same seed gives the same draw z.
        """
        asset = make_asset(seed=7)
        z = np.random.default_rng(7).normal()
        asset.step()
        expected = 10.0 * math.exp(0.03 - 0.5 * 0.04**2 + 0.04 * z)
        self.assertAlmostEqual(asset.revenue, expected)

    def test_zero_volatility_grows_at_growth_rate(self):
        asset = make_asset(volatility=0.0)
        asset.step()
        self.assertAlmostEqual(asset.revenue, 10.0 * math.exp(0.03))

    def test_revenue_stays_positive(self):
        asset = make_asset(volatility=1.0)
        for _ in range(200):
            asset.step()
            self.assertGreater(asset.revenue, 0.0)

    def test_log_growth_has_calibrated_mean_and_spread(self):
        """Over many steps, log growth has mean g - sigma^2 / 2 and standard
        deviation sigma, within sampling error."""
        asset = make_asset(seed=1)
        growth = []
        for _ in range(20_000):
            before = asset.revenue
            asset.step()
            growth.append(math.log(asset.revenue / before))
        self.assertAlmostEqual(np.mean(growth), 0.03 - 0.5 * 0.04**2, delta=0.001)
        self.assertAlmostEqual(np.std(growth), 0.04, delta=0.001)

    def test_same_seed_gives_same_path(self):
        first, second = make_asset(seed=3), make_asset(seed=3)
        for _ in range(10):
            first.step()
            second.step()
        self.assertEqual(first.revenue, second.revenue)


class ShockTest(unittest.TestCase):
    def test_shock_removes_share_of_revenue(self):
        asset = make_asset()
        asset.shock(0.8)
        self.assertAlmostEqual(asset.revenue, 2.0)

    def test_zero_shock_changes_nothing(self):
        asset = make_asset()
        asset.shock(0.0)
        self.assertAlmostEqual(asset.revenue, 10.0)

    def test_full_shock_removes_all_revenue(self):
        asset = make_asset()
        asset.shock(1.0)
        self.assertEqual(asset.revenue, 0.0)
