"""Verification tests for the model in model.py and valuation.py.

Run them from the repository root with ``python -m pytest tests/test_model.py``.
"""

import numpy as np
import pytest

from model import GROWTH, MEAN_REVENUE, REVENUE_SPREAD, VOLATILITY, Economy
from valuation import solve_values


def run(steps=None, **params):
    """Run an economy for ``steps`` steps, or to its final step."""
    model = Economy(**params)
    for _ in range(model.total_steps if steps is None else steps):
        model.step()
    return model


def shock_outcome(**params):
    """Return the failures and the share of market value lost at the shock."""
    model = run(**params)
    data = model.datacollector.get_model_vars_dataframe()
    s = model.invest_steps
    lost = 1 - data["market_value"].iloc[s + 1] / data["market_value"].iloc[s]
    return int(data["failures"].iloc[s + 1]), lost


def test_valuation_matches_worked_example():
    """Book and market values match a three-firm example solved by hand."""
    C = np.array([[0.0, 0.2, 0.1], [0.3, 0.0, 0.2], [0.1, 0.2, 0.0]])
    values = solve_values(C, np.ones(3), np.full(3, 100.0))
    assert values.book == pytest.approx([1.50, 1.75, 1.50])
    assert values.market == pytest.approx([0.90, 1.05, 1.05])
    assert values.market.sum() == pytest.approx(3.0)


def test_simulated_revenue_matches_the_calibration():
    """Asset revenue follows the calibrated growth, volatility, and initial spread."""
    growth, start = [], []
    for seed in range(40):
        model = Economy(seed=seed, invest_prob=0.0, invest_steps=100, total_steps=101)
        previous = np.array([asset.revenue for asset in model.assets])
        start.extend(previous)
        for _ in range(100):
            model.step()
            revenue = np.array([asset.revenue for asset in model.assets])
            growth.extend(np.log(revenue / previous))
            previous = revenue
    growth, start = np.array(growth), np.array(start)
    assert growth.mean() == pytest.approx(GROWTH - VOLATILITY**2 / 2, abs=0.001)
    assert growth.std(ddof=1) == pytest.approx(VOLATILITY, rel=0.02)
    assert np.log(start).std(ddof=1) == pytest.approx(REVENUE_SPREAD, rel=0.1)
    assert start.mean() == pytest.approx(MEAN_REVENUE, rel=0.15)


def test_market_value_equals_own_value_before_the_shock():
    """Without failures, total market value equals total own value at every step."""
    model = Economy(seed=42, threshold=0.9)
    for _ in range(model.invest_steps):
        model.step()
        own = model.own_values.sum()
        assert model.valuation.market.sum() == pytest.approx(own, rel=1e-9)
        assert np.all(model.valuation.book >= model.valuation.market - 1e-9)


def test_outside_investors_always_hold_some_shares():
    """Every firm keeps some outside holders, even with heavy investment."""
    model = Economy(seed=1, threshold=0.9, invest_share=0.5, invest_prob=1.0)
    for _ in range(model.invest_steps):
        model.step()
        assert np.all(model.cross_holdings().sum(axis=0) < 1)


def test_same_seed_gives_the_same_run():
    """A run is fully determined by its seed and settings."""
    first = run(seed=42, threshold=0.9).datacollector.get_model_vars_dataframe()
    second = run(seed=42, threshold=0.9).datacollector.get_model_vars_dataframe()
    other = run(seed=43, threshold=0.9).datacollector.get_model_vars_dataframe()
    assert first.equals(second)
    assert not first.equals(other)


def test_purchase_payments_move_value_without_creating_it():
    """Total market value before the shock does not depend on k."""
    totals = [
        run(steps=50, seed=8, threshold=0.9, k=k).valuation.market.sum()
        for k in (0.0, 0.5, 1.0)
    ]
    assert totals == pytest.approx([totals[0]] * 3, rel=1e-9)


def test_no_commitments_when_k_is_zero():
    """With k = 0, no firm ever owes another for purchases."""
    data = run(seed=42, threshold=0.9, k=0.0).datacollector.get_model_vars_dataframe()
    assert (data["circular_share"] == 0).all()


def test_no_investment_means_no_network():
    """Without investment, no stakes form and book value equals market value."""
    data = run(seed=42, threshold=0.9, invest_prob=0.0).datacollector.get_model_vars_dataframe()
    assert (data["integration"] == 0).all()
    assert (data["diversification"] == 0).all()
    assert data["inflation"].to_numpy() == pytest.approx(1.0)


def test_no_failures_without_a_shock():
    """A shock that removes no revenue fails no firm."""
    failures, lost = shock_outcome(seed=42, threshold=0.9, shock_size=0.0)
    assert failures == 0
    assert lost == pytest.approx(0.0, abs=1e-12)


def test_failures_never_fall_as_the_threshold_rises():
    """A stricter failure threshold never fails fewer firms."""
    failures = [
        shock_outcome(seed=42, threshold=t)[0] for t in (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0)
    ]
    assert failures == sorted(failures)


def test_failures_never_fall_as_the_shock_grows():
    """A larger shock never fails fewer firms."""
    failures = [
        shock_outcome(seed=42, threshold=0.9, shock_size=s)[0]
        for s in (0.0, 0.1, 0.15, 0.2, 0.3, 0.5, 0.8, 1.0)
    ]
    assert failures == sorted(failures)


@pytest.mark.parametrize(
    ("params", "failures", "lost"),
    [
        (dict(seed=42, shock_size=0.10), 0, 0.015),
        (dict(seed=42, shock_size=0.15), 3, 0.173),
        (dict(seed=42, shock_size=0.50), 3, 0.226),
        (dict(seed=42, shock_size=0.80), 3, 0.271),
        (dict(seed=1, shock_size=0.15, invest_share=0.05, invest_prob=0.2), 3, 0.373),
        (dict(seed=1, shock_size=0.15, invest_share=0.30, invest_prob=0.2), 10, 0.949),
        (dict(seed=1, shock_size=0.15, invest_share=0.50, invest_prob=0.5), 0, 0.042),
        (dict(seed=1, shock_size=0.15, invest_share=0.50, invest_prob=1.0), 0, 0.019),
        (dict(seed=42, invest_steps=20, total_steps=70), 3, 0.289),
        (dict(seed=42, invest_steps=100, total_steps=150), 4, 0.267),
        (dict(seed=42, invest_steps=150, total_steps=200), 10, 1.049),
        (dict(seed=8, k=0.0), 3, 0.554),
        (dict(seed=8, k=0.5), 3, 0.556),
        (dict(seed=8, k=1.0), 3, 0.557),
        (dict(seed=42, invest_share=0.05, invest_prob=1.0), 10, 1.085),
        (dict(seed=42, invest_share=0.05, invest_prob=1.0, invest_by_value=False), 10, 1.108),
    ],
)
def test_reproduces_the_reported_runs(params, failures, lost):
    """Each run reported in the Results gives the same failures and losses."""
    got_failures, got_lost = shock_outcome(threshold=0.9, **params)
    assert got_failures == failures
    assert got_lost == pytest.approx(lost, abs=0.0005)
