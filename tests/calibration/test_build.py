"""Unit tests of build.py, on small synthetic filings and tables.

Run the tests from the repository root:

    python -m pytest tests -v
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import random
import statistics
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build

D = dt.date.fromisoformat
B = 1e9  # build.py reports money in billions.


def fact(val, end, start=None, *, filed="2020-01-01", form="10-Q", accn="0001"):
    """Return a company-facts fact, in the form in which the SEC returns it."""
    row = {"end": end, "val": val, "accn": accn, "fy": 2020, "fp": "Q1",
           "form": form, "filed": filed}
    if start is not None:
        row["start"] = start
    return row


def facts(**concepts) -> dict:
    """Return the us-gaap part of company facts, which maps each concept name to
    its facts.
    """
    return {name: {"units": {"USD": rows}} for name, rows in concepts.items()}


QUARTERS = [("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31")]


def calendar_quarters(year: int, values, **kwargs) -> list[dict]:
    return [
        fact(v * B, f"{year}-{end}", f"{year}-{start}", **kwargs)
        for (start, end), v in zip(QUARTERS, values)
    ]


def calendar_year(year: int, value, **kwargs) -> dict:
    return fact(value * B, f"{year}-12-31", f"{year}-01-01", form="10-K", **kwargs)


class LatestFactsTest(unittest.TestCase):
    def test_latest_filing_wins_across_concepts(self):
        f = facts(
            Revenues=[fact(1, "2017-03-31", "2017-01-01", filed="2017-05-01")],
            Other=[fact(2, "2017-03-31", "2017-01-01", filed="2018-05-01")],
        )
        (only,) = build.latest_facts(f, ["Revenues", "Other"], instant=False).values()
        self.assertEqual((only["val"], only["concept"]), (2, "Other"))

    def test_tie_goes_to_earlier_concept(self):
        f = facts(
            Revenues=[fact(1, "2017-03-31", "2017-01-01")],
            Other=[fact(2, "2017-03-31", "2017-01-01")],
        )
        for order, expected in [(["Revenues", "Other"], 1), (["Other", "Revenues"], 2)]:
            (only,) = build.latest_facts(f, order, instant=False).values()
            self.assertEqual(only["val"], expected)

    def test_separates_instants_from_durations(self):
        f = facts(Assets=[fact(5, "2017-03-31"), fact(6, "2017-03-31", "2017-01-01")])
        self.assertEqual(
            build.latest_facts(f, ["Assets"], instant=True), {D("2017-03-31"): mock.ANY}
        )
        self.assertEqual(build.latest_facts(f, ["Assets"], instant=True)[D("2017-03-31")]["val"], 5)
        durations = build.latest_facts(f, ["Assets"], instant=False)
        self.assertEqual(list(durations), [(D("2017-01-01"), D("2017-03-31"))])

    def test_ignores_missing_concepts_and_other_units(self):
        f = {"Revenues": {"units": {"EUR": [fact(1, "2017-03-31", "2017-01-01")]}}}
        self.assertEqual(build.latest_facts(f, ["Revenues", "Missing"], instant=False), {})


class PeriodTest(unittest.TestCase):
    def test_is_quarter(self):
        self.assertTrue(build.is_quarter(D("2025-01-01"), D("2025-03-31")))  # A quarter of 89 days.
        # A quarter of 14 weeks.
        self.assertTrue(build.is_quarter(D("2021-12-26"), D("2022-04-02")))
        self.assertFalse(build.is_quarter(D("2025-01-01"), D("2025-06-30")))  # A half year.
        self.assertFalse(build.is_quarter(D("2025-01-01"), D("2025-01-31")))

    def test_is_year(self):
        self.assertTrue(build.is_year(D("2025-01-01"), D("2025-12-31")))
        self.assertTrue(build.is_year(D("2021-12-26"), D("2022-12-31")))  # A year of 53 weeks.
        # A period of nine months.
        self.assertFalse(build.is_year(D("2025-01-01"), D("2025-09-30")))

    def test_unbroken(self):
        q1 = (D("2025-01-01"), D("2025-03-31"))
        q2 = (D("2025-04-01"), D("2025-06-30"))
        q3 = (D("2025-07-01"), D("2025-09-30"))
        self.assertTrue(build.unbroken([q1, q2, q3]))
        self.assertTrue(build.unbroken([q1]))
        self.assertTrue(build.unbroken([]))
        self.assertFalse(build.unbroken([q1, q3]))


class FiscalLabelTest(unittest.TestCase):
    def test_nvidia_style_year_ending_in_january(self):
        years = [(D("2025-01-27"), D("2026-01-25"))]
        cases = {
            "2025-04-27": (2026, 1), "2025-07-27": (2026, 2), "2025-10-26": (2026, 3),
            "2026-01-25": (2026, 4),
            # Quarters after the last reported year fall in the following year.
            "2026-04-26": (2027, 1), "2026-07-26": (2027, 2),
        }
        for end, expected in cases.items():
            self.assertEqual(build.fiscal_label(D(end), years), expected, end)

    def test_microsoft_style_year_ending_in_june(self):
        years = [(D("2025-07-01"), D("2026-06-30"))]
        self.assertEqual(build.fiscal_label(D("2025-09-30"), years), (2026, 1))
        self.assertEqual(build.fiscal_label(D("2026-09-30"), years), (2027, 1))

    def test_53_week_year(self):
        # AMD's year, with a first quarter of 14 weeks.
        years = [(D("2021-12-26"), D("2022-12-31"))]
        for end, quarter in [("2022-04-02", 1), ("2022-07-02", 2), ("2022-10-01", 3),
                             ("2022-12-31", 4)]:
            self.assertEqual(build.fiscal_label(D(end), years), (2022, quarter))

    def test_quarter_in_no_year(self):
        years = [(D("2025-01-01"), D("2025-12-31")), (D("2027-01-01"), D("2027-12-31"))]
        with self.assertRaises(ValueError):
            build.fiscal_label(D("2026-03-31"), years)  # A quarter in a gap between years.
        with self.assertRaises(ValueError):
            build.fiscal_label(D("2024-12-31"), years)  # A quarter before the first year.
        with self.assertRaises(ValueError):
            # A quarter beyond the year after the last year.
            build.fiscal_label(D("2029-03-31"), years)
        with self.assertRaises(ValueError):
            build.fiscal_label(D("2025-03-31"), [])


class QuarterlyRevenueTest(unittest.TestCase):
    def series(self, **concepts):
        return build.quarterly_revenue(facts(**concepts))

    def test_derives_fourth_quarter(self):
        rows = self.series(
            Revenues=calendar_quarters(2024, [20, 25, 30]) + [calendar_year(2024, 100, accn="K")]
        )
        self.assertEqual([r["revenue"] for r in rows], [20, 25, 30, 25])
        q4 = rows[-1]
        self.assertEqual((q4["start"], q4["end"]), (D("2024-10-01"), D("2024-12-31")))
        self.assertTrue(q4["q4_derived"])
        self.assertEqual(q4["q4_reported"], "")
        self.assertEqual((q4["form"], q4["accession"]), ("10-K", "K"))
        self.assertEqual([r["fiscal_quarter"] for r in rows], [1, 2, 3, 4])
        self.assertEqual({r["fiscal_year"] for r in rows}, {2024})
        self.assertEqual([r["q4_derived"] for r in rows[:3]], [False] * 3)

    def test_replaces_mistagged_fourth_quarter(self):
        """Oracle's 10-K filings tag the year's revenue with the dates of the
        fourth quarter.
        """
        mistag = fact(100 * B, "2024-12-31", "2024-10-01", form="10-K", filed="2025-02-01")
        rows = self.series(
            Revenues=calendar_quarters(2024, [20, 25, 30]) + [calendar_year(2024, 100), mistag]
        )
        self.assertEqual(rows[-1]["revenue"], 25)
        self.assertEqual(rows[-1]["q4_reported"], 100)

    def test_agreeing_fourth_quarter_is_not_flagged(self):
        reported = fact(25.1 * B, "2024-12-31", "2024-10-01", form="10-K")
        rows = self.series(
            Revenues=calendar_quarters(2024, [20, 25, 30]) + [calendar_year(2024, 100), reported]
        )
        self.assertEqual(rows[-1]["revenue"], 25)
        self.assertEqual(rows[-1]["q4_reported"], "")

    def test_reported_fourth_quarter_kept_without_full_year(self):
        q4 = fact(26 * B, "2024-12-31", "2024-10-01", form="10-K")
        rows = self.series(
            Revenues=calendar_quarters(2024, [20, 25, 30]) + [q4, calendar_year(2023, 90)]
        )
        self.assertEqual(rows[-1]["revenue"], 26)
        self.assertFalse(rows[-1]["q4_derived"])
        self.assertEqual([r["fiscal_quarter"] for r in rows], [1, 2, 3, 4])
        self.assertEqual({r["fiscal_year"] for r in rows}, {2024})

    def test_uses_latest_restatement(self):
        old = calendar_quarters(2024, [20, 25, 30], filed="2024-11-01")
        new = calendar_quarters(2024, [21, 26, 31], filed="2025-11-01")
        rows = self.series(
            SalesRevenueNet=old,
            RevenueFromContractWithCustomerExcludingAssessedTax=new
            + [calendar_year(2024, 110)],
        )
        self.assertEqual([r["revenue"] for r in rows], [21, 26, 31, 32])
        self.assertEqual(
            {r["concept"] for r in rows}, {"RevenueFromContractWithCustomerExcludingAssessedTax"}
        )

    def test_ignores_other_concepts(self):
        """Product revenue (SalesRevenueGoodsNet) is ignored.

        Product revenue is part of revenue, but it is not all of revenue.
        """
        rows = self.series(
            Revenues=calendar_quarters(2024, [20, 25, 30]) + [calendar_year(2023, 80)],
            SalesRevenueGoodsNet=calendar_quarters(2024, [1, 2, 3], filed="2030-01-01"),
        )
        self.assertEqual([r["revenue"] for r in rows], [20, 25, 30])

    def test_ignores_half_years_and_nine_months(self):
        rows = self.series(
            Revenues=calendar_quarters(2024, [20, 25, 30])
            + [fact(45 * B, "2024-06-30", "2024-01-01"), fact(75 * B, "2024-09-30", "2024-01-01"),
               calendar_year(2023, 80)]
        )
        self.assertEqual([r["revenue"] for r in rows], [20, 25, 30])

    def test_stops_at_cutoff(self):
        rows = self.series(
            Revenues=calendar_quarters(2026, [1, 2, 3, 4]) + calendar_quarters(2027, [5])
            + [calendar_year(2025, 9)]
        )
        self.assertEqual(rows[-1]["end"], build.CUTOFF)
        self.assertEqual(len(rows), 3)

    def test_starts_after_last_gap(self):
        quarters = calendar_quarters(2023, [1, 2, 3, 4]) + calendar_quarters(2024, [5, 6, 7, 8])
        del quarters[2]  # Q3 2023 is missing.
        rows = self.series(Revenues=quarters + [calendar_year(2023, 10)])
        self.assertEqual([r["revenue"] for r in rows], [4, 5, 6, 7, 8])
        self.assertEqual([r["fiscal_quarter"] for r in rows], [4, 1, 2, 3, 4])

    def test_keeps_last_saved_quarters(self):
        quarters = [q for year in range(2020, 2026) for q in calendar_quarters(year, [1, 2, 3, 4])]
        quarters += [calendar_year(year, 10) for year in range(2020, 2026)]
        with mock.patch.object(build, "SAVED_QUARTERS", 5):
            rows = self.series(Revenues=quarters)
        self.assertEqual([r["end"] for r in rows][0], D("2024-12-31"))
        self.assertEqual(len(rows), 5)


class QuarterlyOperatingIncomeTest(unittest.TestCase):
    def series(self, **concepts):
        return build.quarterly_operating_income(facts(**concepts))

    def test_derives_fourth_quarter_loss(self):
        rows = self.series(
            OperatingIncomeLoss=calendar_quarters(2024, [5, 3, 4]) + [calendar_year(2024, 10)]
        )
        self.assertEqual([r["operating_income"] for r in rows], [5, 3, 4, -2])
        self.assertTrue(rows[-1]["q4_derived"])
        self.assertNotIn("revenue", rows[0])

    def test_tolerance_is_relative_to_size_of_loss(self):
        """A reported fourth-quarter loss within 0.5% of the derived loss is not
        flagged.

        A tag for the full year with the dates of the fourth quarter is flagged.
        """
        quarters = calendar_quarters(2024, [5, 3, 4]) + [calendar_year(2024, 10)]
        close = fact(-2.005 * B, "2024-12-31", "2024-10-01", form="10-K")
        rows = self.series(OperatingIncomeLoss=quarters + [close])
        self.assertEqual(rows[-1]["q4_reported"], "")
        mistag = fact(10 * B, "2024-12-31", "2024-10-01", form="10-K")
        rows = self.series(OperatingIncomeLoss=quarters + [mistag])
        self.assertEqual(rows[-1]["operating_income"], -2)
        self.assertEqual(rows[-1]["q4_reported"], 10)

    def test_ignores_revenue(self):
        rows = self.series(
            OperatingIncomeLoss=calendar_quarters(2024, [5, 3, 4]) + [calendar_year(2023, 9)],
            Revenues=calendar_quarters(2024, [20, 25, 30], filed="2030-01-01"),
        )
        self.assertEqual([r["operating_income"] for r in rows], [5, 3, 4])


class BalanceSheetTest(unittest.TestCase):
    def test_latest_balance_sheet_before_cutoff(self):
        f = facts(
            Assets=[fact(900 * B, "2026-06-30"), fact(1000 * B, "2026-09-30", accn="Q3"),
                    fact(1100 * B, "2026-12-31")],
            CashAndCashEquivalentsAtCarryingValue=[fact(50 * B, "2026-09-30"),
                                                   fact(40 * B, "2026-06-30")],
            ShortTermInvestments=[fact(7 * B, "2026-09-30")],
            MarketableSecuritiesCurrent=[fact(60 * B, "2026-09-30")],
        )
        sheet = build.balance_sheet(f)
        self.assertEqual(sheet["end"], D("2026-09-30"))
        self.assertEqual(sheet["cash_and_equivalents"], 50)
        # MarketableSecuritiesCurrent comes first in SECURITIES, so it is used.
        self.assertEqual(sheet["securities"], 60)
        self.assertEqual(sheet["securities_concept"], "MarketableSecuritiesCurrent")
        self.assertEqual(sheet["cash"], 110)
        self.assertEqual(sheet["total_assets"], 1000)
        self.assertEqual(sheet["accession"], "Q3")

    def test_no_securities(self):
        f = facts(
            Assets=[fact(100 * B, "2026-08-02")],
            CashAndCashEquivalentsAtCarryingValue=[fact(24 * B, "2026-08-02")],
            MarketableSecuritiesCurrent=[fact(5 * B, "2025-11-02")],  # A fact at an earlier date.
        )
        sheet = build.balance_sheet(f)
        self.assertEqual((sheet["securities"], sheet["securities_concept"]), (0, ""))
        self.assertEqual(sheet["cash"], 24)


class RdTest(unittest.TestCase):
    def test_latest_year_before_cutoff(self):
        f = facts(
            ResearchAndDevelopmentExpense=[
                calendar_year(2024, 10), calendar_year(2025, 12), calendar_year(2026, 14),
                fact(3 * B, "2025-03-31", "2025-01-01"),  # A quarter, which is ignored.
            ],
            Revenues=[calendar_year(2024, 80), calendar_year(2025, 100), calendar_year(2026, 120)],
        )
        rd = build.rd_latest_year(f)
        self.assertEqual((rd["fiscal_year"], rd["rd"], rd["revenue"]), (2025, 12, 100))
        self.assertAlmostEqual(rd["rd_share"], 0.12)

    def test_none_without_rd(self):
        f = facts(Revenues=[calendar_year(2025, 100)],
                  TechnologyAndInfrastructureExpense=[calendar_year(2025, 90)])
        self.assertIsNone(build.rd_latest_year(f))


class EstimatorTest(unittest.TestCase):
    @staticmethod
    def rows(levels, start_quarter=1):
        return [
            {"revenue": level, "fiscal_quarter": (start_quarter - 1 + i) % 4 + 1}
            for i, level in enumerate(levels)
        ]

    def test_gbm(self):
        g, sigma = build.gbm([0.01, 0.03])
        self.assertAlmostEqual(sigma, math.sqrt(2e-4))
        self.assertAlmostEqual(g, 0.02 + 1e-4)
        x = [0.01, 0.02, 0.03, 0.06, 0.08]
        _, sigma = build.gbm(x, ddof=3)
        mean = statistics.fmean(x)
        self.assertAlmostEqual(sigma, math.sqrt(sum((v - mean) ** 2 for v in x) / 2))

    def test_seasonal_series_with_steady_growth(self):
        """A series with pure seasonality and steady growth.

        g is the growth, and sigma is 0.
        """
        season = {1: 0.0, 2: 0.1, 3: -0.05, 4: 0.2}
        rows = [
            {"revenue": 50 * math.exp(0.03 * t + season[t % 4 + 1]), "fiscal_quarter": t % 4 + 1}
            for t in range(21)
        ]
        g, sigma = build.quarterly_estimates(rows)
        self.assertAlmostEqual(g, 0.03)
        self.assertAlmostEqual(sigma, 0.0)

    def test_seasonal_adjustment_loses_four_degrees_of_freedom(self):
        rng = random.Random(1)
        rows = self.rows([100 * math.exp(rng.gauss(0, 0.05) + 0.02 * t) for t in range(21)])
        x = [math.log(b["revenue"] / a["revenue"]) for a, b in zip(rows, rows[1:])]
        q = [r["fiscal_quarter"] for r in rows[1:]]
        residual = [v - statistics.fmean(w for w, p in zip(x, q) if p == k) for v, k in zip(x, q)]
        sigma = math.sqrt(sum(r**2 for r in residual) / (20 - 4))
        g, s = build.quarterly_estimates(rows)
        self.assertAlmostEqual(s, sigma)
        self.assertAlmostEqual(g, statistics.fmean(x) + sigma**2 / 2)

    def test_annual_estimates(self):
        g, sigma = build.annual_estimates(self.rows([math.exp(0.02 * t) for t in range(21)]))
        self.assertAlmostEqual(g, 0.02)
        self.assertAlmostEqual(sigma, 0.0)
        levels = [1, 1, 1, 1, math.exp(0.1), math.exp(0.3)]
        g, sigma = build.annual_estimates(self.rows(levels))  # Annual growth of 0.1 and 0.3.
        self.assertAlmostEqual(sigma, math.sqrt(0.02) / 2)
        self.assertAlmostEqual(g, (0.2 + 0.01) / 4)

    def test_last_years(self):
        rows = list(range(30))
        self.assertEqual(build.last_years(rows, 5), list(range(9, 30)))
        self.assertIsNone(build.last_years(rows, 10))


class CostEstimatorTest(unittest.TestCase):
    SEASON = {1: 0.0, 2: 0.1, 3: -0.05, 4: 0.2}

    def revenue(self, t: int, noise: float) -> float:
        return 50 * math.exp(0.03 * t + self.SEASON[t % 4 + 1] + noise)

    def test_operating_margin(self):
        rows = [{"revenue": 10, "operating_income": 1}, {"revenue": 30, "operating_income": 9}]
        self.assertAlmostEqual(build.operating_margin(rows), 10 / 40)

    def test_slope(self):
        self.assertAlmostEqual(build.slope([0, 1, 2], [1, 3, 5]), 2.0)
        self.assertAlmostEqual(build.slope([1, 2, 3, 4], [5, 5, 5, 5]), 0.0)

    def test_constant_elasticity(self):
        """Costs that move with revenue to the power 0.6, with their own
        seasonality and trend.

        Both estimators give exactly 0.6.
        """
        rng = random.Random(2)
        cost_season = {1: 0.0, 2: -0.03, 3: 0.04, 4: 0.1}
        rows = []
        for t in range(21):
            revenue = self.revenue(t, rng.gauss(0, 0.05))
            cost = 0.4 * math.exp(0.01 * t + cost_season[t % 4 + 1]) * revenue**0.6
            rows.append(
                {"revenue": revenue, "operating_income": revenue - cost, "fiscal_quarter": t % 4 + 1}
            )
        self.assertAlmostEqual(build.quarterly_cost_elasticity(rows), 0.6)
        self.assertAlmostEqual(build.annual_cost_elasticity(rows), 0.6)

    def test_fixed_and_variable_costs(self):
        """Variable costs of 0.5 of revenue, and fixed costs of 0.2 of revenue
        on its trend, as in the model.

        Both estimators give approximately the variable share of costs, which is
        0.5 / 0.7.
        """
        rng = random.Random(3)
        rows = []
        for t in range(21):
            revenue = self.revenue(t, rng.gauss(0, 0.02))
            cost = 0.5 * revenue + 0.2 * self.revenue(t, 0.0)
            rows.append(
                {"revenue": revenue, "operating_income": revenue - cost, "fiscal_quarter": t % 4 + 1}
            )
        self.assertAlmostEqual(build.quarterly_cost_elasticity(rows), 0.5 / 0.7, delta=0.01)
        self.assertAlmostEqual(build.annual_cost_elasticity(rows), 0.5 / 0.7, delta=0.01)


class DamodaranTest(unittest.TestCase):
    HTML = """<html><body><p>Date of Analysis</p>
    <table>
      <tr><td>Industry Name</td><td>Number of firms</td><td>EV/Sales</td><td>Margin</td></tr>
      <tr><td><b>Semi</b>conductor</td><td>66</td><td> 15.70 </td><td>35.31%</td></tr>
      <tr><td></td><td></td><td></td><td></td></tr>
      <tr><td>Software (System &amp; Application)</td><td>309</td><td>$1,141.00</td>
          <td>-0.30%</td></tr>
      <tr><td>Footnote</td></tr>
    </table></body></html>"""

    def test_number(self):
        self.assertEqual(build.number("$1,234.5"), 1234.5)
        self.assertEqual(build.number("12.5%"), 0.125)
        self.assertEqual(build.number("-0.30%"), -0.003)
        self.assertEqual(build.number("52"), 52)
        self.assertIsInstance(build.number("52"), int)
        self.assertEqual(build.number("NA"), "NA")
        self.assertEqual(build.number(""), "")

    def test_damodaran_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "damodaran").mkdir()
            (Path(tmp) / "damodaran" / "x.html").write_text(self.HTML, encoding="utf-8")
            with mock.patch.object(build, "RAW", Path(tmp)):
                table = build.damodaran_table("x")
        self.assertEqual(
            table,
            [
                {"Industry Name": "Semiconductor", "Number of firms": 66, "EV/Sales": 15.70,
                 "Margin": 0.3531},
                {"Industry Name": "Software (System & Application)", "Number of firms": 309,
                 "EV/Sales": 1141.0, "Margin": -0.003},
            ],
        )
        tables = {"x": table}
        self.assertEqual(build.damodaran_row(tables, "x", "Semiconductor", "EV/Sales"), 15.70)
        with self.assertRaises(ValueError):
            build.damodaran_row(tables, "x", "Steel", "EV/Sales")


class OutputTest(unittest.TestCase):
    def test_cell(self):
        self.assertEqual(build.cell(1 / 3), 0.333333)
        self.assertEqual(build.cell(math.nan), "")
        self.assertEqual(build.cell("text"), "text")
        self.assertEqual(build.cell(D("2026-09-30")), D("2026-09-30"))

    def test_write_csv(self):
        rows = [{"a": 1.23456789, "b": math.nan, "c": D("2026-09-30")}, {"a": 2, "b": "x", "c": ""}]
        with tempfile.TemporaryDirectory() as tmp:
            final = Path(tmp) / "final"
            with mock.patch.object(build, "FINAL", final), mock.patch("builtins.print"):
                build.write_csv("t.csv", rows)
            text = (final / "t.csv").read_text()
            with open(final / "t.csv") as file:
                read = list(csv.DictReader(file))
        self.assertEqual(text.splitlines()[0], "a,b,c")
        self.assertEqual(read[0], {"a": "1.234568", "b": "", "c": "2026-09-30"})
        self.assertEqual(read[1], {"a": "2", "b": "x", "c": ""})

    def test_model_constants(self):
        source = 'import x\nA = 74.0  # comment\nB = 10\nC = "text"\nD = A * 2\n\ndef f():\n    E = 1\n'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "economy.py"
            path.write_text(source)
            with mock.patch.object(build, "ECONOMY", path):
                constants = build.model_constants()
        self.assertEqual(constants, {"A": 74.0, "B": 10, "C": "text"})

