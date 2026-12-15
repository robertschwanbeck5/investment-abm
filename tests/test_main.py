"""Tests of main.py."""

from __future__ import annotations

import contextlib
import io
import unittest

from main import main


class MainTest(unittest.TestCase):
    def test_prints_four_rows_of_collected_data(self):
        """The start, the steps before and after the shock, and the end, under a
        header row."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(k=0.5, seed=42)
        lines = output.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 5)
        self.assertIn("market_value", lines[0])
        self.assertEqual([line.split()[0] for line in lines[1:]], ["0", "50", "51", "100"])

    def test_same_seed_prints_the_same(self):
        outputs = []
        for _ in range(2):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                main(k=0.0, seed=3)
            outputs.append(output.getvalue())
        self.assertEqual(outputs[0], outputs[1])
