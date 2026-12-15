"""Tests of app.py.

The tests import the dashboard without serving it. They check the table of
firms and the dashboard's settings. They do not render the Solara components.
"""

from __future__ import annotations

import inspect
import unittest

import numpy as np

import app
from model import Economy


class FirmTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.economy = Economy(num_firms=5, invest_steps=10, total_steps=20, seed=2)
        cls.economy.run_model()
        cls.table = app.firm_table(cls.economy)

    def test_one_row_per_firm(self):
        self.assertEqual(list(self.table.index), [f"F{i}" for i in range(5)])

    def test_sources_add_up_to_book_value(self):
        """Book value is cash, plus asset value, plus what is owed to the firm,
        minus what it owes, plus stakes, minus losses from failures."""
        total = (
            self.table["Cash"]
            + self.table["Asset value"]
            + self.table["Owed to firm"]
            - self.table["Owed by firm"]
            + self.table["Stakes in firms"]
            - self.table["Failure losses"]
        )
        np.testing.assert_allclose(total, self.table["Book"], atol=1e-6)

    def test_failure_losses_are_not_negative(self):
        self.assertTrue((self.table["Failure losses"] >= 0).all())

    def test_values_match_the_economy(self):
        np.testing.assert_allclose(self.table["Book"], self.economy.valuation.book)
        np.testing.assert_allclose(self.table["Market"], self.economy.valuation.market)


class SettingsTest(unittest.TestCase):
    def test_every_setting_is_an_argument_of_the_economy(self):
        arguments = inspect.signature(Economy).parameters
        for name in app.model_params:
            self.assertIn(name, arguments)

    def test_defaults_match_the_economy(self):
        """The dashboard starts from the economy's own defaults.

        The seed is the exception. The economy has no default seed, and the
        dashboard starts from seed 42, so that its first run can be reproduced.
        """
        arguments = inspect.signature(Economy).parameters
        for name, setting in app.model_params.items():
            if name == "seed":
                continue
            value = setting["value"] if isinstance(setting, dict) else setting.value
            self.assertEqual(value, arguments[name].default, name)

    def test_dashboard_starts_from_seed_42(self):
        self.assertEqual(app.model_params["seed"]["value"], 42)
