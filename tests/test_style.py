"""Tests of style.py."""

from __future__ import annotations

import re
import unittest

import matplotlib as mpl

import style


class ColorsTest(unittest.TestCase):
    def test_colors_are_hex_codes(self):
        for name in ("BLUE", "ORANGE", "GREEN", "VIOLET", "RED", "TEXT", "MUTED"):
            self.assertRegex(getattr(style, name), re.compile(r"^#[0-9a-f]{6}$"))

    def test_series_colors_are_distinct(self):
        colors = [style.BLUE, style.ORANGE, style.GREEN, style.VIOLET, style.RED]
        self.assertEqual(len(set(colors)), len(colors))


class RcParamsTest(unittest.TestCase):
    def test_import_applies_the_style(self):
        self.assertFalse(mpl.rcParams["axes.spines.top"])
        self.assertFalse(mpl.rcParams["axes.spines.right"])
        self.assertFalse(mpl.rcParams["legend.frameon"])
        self.assertEqual(mpl.rcParams["axes.titlelocation"], "left")
