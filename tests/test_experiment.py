"""Tests of experiment.py.

The tests run single runs and draw the chart. They do not call `main`, which
runs every value of k with every seed and writes to `results/`.
"""

from __future__ import annotations

import unittest

import pandas as pd
from matplotlib.figure import Figure

import experiment
from experiment import K_VALUES, plot, run_once

RUN_COLUMNS = {
    "k",
    "seed",
    "book_growth",
    "market_growth",
    "inflation",
    "circular_share",
    "concentration",
    "integration",
    "diversification",
    "failures",
    "contagion_failures",
    "waves",
    "value_lost",
    "failures_end",
    "contagion_failures_end",
    "waves_end",
}


class RunOnceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.outcomes, cls.firms = run_once(0.5, 0)

    def test_run_has_every_outcome(self):
        self.assertEqual(set(self.outcomes), RUN_COLUMNS)
        self.assertEqual(self.outcomes["k"], 0.5)
        self.assertEqual(self.outcomes["seed"], 0)

    def test_firms_has_one_row_per_firm(self):
        self.assertEqual(len(self.firms), 10)
        self.assertEqual(
            list(self.firms.columns),
            ["k", "seed", "growth", "circular_share", "shocked", "failed", "failed_end"],
        )

    def test_failures_are_counts_of_firms(self):
        self.assertEqual(self.outcomes["failures"], self.firms.failed.sum())
        self.assertEqual(self.outcomes["failures_end"], self.firms.failed_end.sum())
        self.assertLessEqual(self.outcomes["contagion_failures"], self.outcomes["failures"])

    def test_failed_firms_stay_failed_to_the_end(self):
        self.assertTrue((self.firms.failed_end | ~self.firms.failed).all())

    def test_shares_lie_between_zero_and_one(self):
        self.assertGreaterEqual(self.outcomes["integration"], 0.0)
        self.assertLess(self.outcomes["integration"], 1.0)
        self.assertGreater(self.outcomes["concentration"], 0.0)
        self.assertLessEqual(self.outcomes["concentration"], 1.0)

    def test_same_seed_gives_same_outcomes(self):
        again, _ = run_once(0.5, 0)
        self.assertEqual(again, self.outcomes)

    def test_no_commitments_when_k_is_zero(self):
        run, _ = run_once(0.0, 0)
        self.assertEqual(run["circular_share"], 0.0)


class PlotTest(unittest.TestCase):
    def test_plot_draws_four_panels(self):
        runs = pd.DataFrame(
            [dict.fromkeys(RUN_COLUMNS, 0.0) | {"k": k, "seed": 0} for k in K_VALUES]
        )
        figure = plot(runs)
        self.assertIsInstance(figure, Figure)
        self.assertEqual(len(figure.axes), 4)


class ResultsPathTest(unittest.TestCase):
    def test_results_go_next_to_the_script(self):
        self.assertEqual(experiment.RESULTS.name, "results")
        self.assertEqual(
            experiment.RESULTS.parent, experiment.Path(experiment.__file__).parent
        )
