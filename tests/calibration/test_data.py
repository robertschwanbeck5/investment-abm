"""Tests that the saved calibration data come through accurately.

The tests check each step. They check the raw files against the manifest and the
sources. They check the tables in params/ against the raw files. They check the
technical annex and economy.py against the tables. Wherever they can, the tests
recalculate a figure with separate code, rather than call build.py. For example,
they use their own lookups in the raw filings, a regex in place of build.py's
HTML parser, and least squares in place of build.py's seasonal adjustment.

Run the tests from the repository root:

    python -m pytest tests -v
"""

from __future__ import annotations

import contextlib
import csv
import datetime as dt
import functools
import gzip
import hashlib
import html
import io
import json
import math
import re
import statistics
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest import mock

import numpy as np

import build
import fetch

DATA = Path(__file__).resolve().parents[2] / "data"
RAW = DATA / "raw"
FINAL = DATA / "params"
REPORT = DATA.parent / "products" / "technical-annex" / "calibration.qmd"
ECONOMY = DATA.parent / "source" / "model" / "economy.py"

CUTOFF = dt.date(2026, 9, 30)
# The latest quarters and balance sheets end between this date and CUTOFF.
LATEST = dt.date(2026, 7, 1)
CIK = {name: cik for name, _, cik in fetch.FIRMS}
CALIBRATED = ["Amazon", "Alphabet", "Microsoft", "Nvidia", "Meta", "Broadcom", "Oracle", "AMD"]
ENTITY = {
    "Amazon": "AMAZON.COM, INC.",
    "Alphabet": "Alphabet Inc.",
    "Microsoft": "MICROSOFT CORP",
    "Nvidia": "NVIDIA CORP",
    "Meta": "Meta Platforms, Inc.",
    "Broadcom": "Broadcom Inc.",
    "Oracle": "ORACLE CORP",
    "AMD": "ADVANCED MICRO DEVICES INC",
    "CoreWeave": "CoreWeave, Inc.",
}
REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)
OPERATING_INCOME_TAGS = ("OperatingIncomeLoss",)
SECURITIES_TAGS = (
    "MarketableSecuritiesCurrent",
    "ShortTermInvestments",
    "DebtSecuritiesCurrent",
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
)
INDUSTRIES = ["Semiconductor", "Software (System & Application)", "Total Market"]
D = dt.date.fromisoformat


# Helpers, independent of build.py


def table(name: str) -> list[dict]:
    with open(FINAL / name) as file:
        return list(csv.DictReader(file))


def by_firm(rows: list[dict]) -> dict[str, list[dict]]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["firm"]].append(row)
    return grouped


@functools.cache
def us_gaap(firm: str) -> dict:
    with gzip.open(RAW / "sec" / f"CIK{CIK[firm]:010d}.json.gz") as file:
        return json.load(file)["facts"]["us-gaap"]


def raw_facts(firm: str, tags, start: str | None, end: str) -> list[dict]:
    """Return all USD facts for the period in any of ``tags``, each with its
    tag.
    """
    found = []
    for tag in tags:
        for row in us_gaap(firm).get(tag, {}).get("units", {}).get("USD", []):
            if row["end"] == end and row.get("start") == start:
                found.append({**row, "tag": tag})
    return found


def latest_values(firm: str, tags, start: str | None, end: str) -> set[float]:
    """Return the values filed last for the period, in billions."""
    found = raw_facts(firm, tags, start, end)
    last = max(row["filed"] for row in found)
    return {row["val"] / 1e9 for row in found if row["filed"] == last}


def latest_value(firm, tags, start, end) -> float:
    (value,) = latest_values(firm, tags, start, end)
    return value


def model_constants() -> dict[str, float]:
    pattern = re.compile(r"^([A-Z_]+) = ([0-9.]+)", re.M)
    return {name: float(value) for name, value in pattern.findall(ECONOMY.read_text())}


def html_rows(name: str) -> list[list[str]]:
    """Return the rows of a Damodaran page, found with a regex rather than an
    HTML parser.
    """
    text = (RAW / "damodaran" / f"{name}.html").read_text(encoding="utf-8")
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S | re.I)
        cells = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", c)).split()) for c in cells]
        if any(cells):
            rows.append(cells)
    return rows


def page_number(text: str):
    text = text.replace("$", "").replace(",", "")
    return float(text[:-1]) / 100 if text.endswith("%") else float(text)


def damodaran(dataset: str, industry: str, column: str) -> float:
    rows = html_rows(dataset)
    header = rows[0]
    (row,) = [r for r in rows if r[0] == industry]
    return page_number(row[header.index(column)])


def median(values) -> float:
    return statistics.median(float(v) for v in values if v != "")


# Raw files


class RawFilesTest(unittest.TestCase):
    def test_manifest_matches_files(self):
        manifest = json.loads((RAW / "manifest.json").read_text())
        on_disk = sorted(
            str(p.relative_to(RAW)) for p in RAW.rglob("*") if p.is_file() and p.name != "manifest.json"
        )
        self.assertEqual(sorted(manifest), on_disk)
        for relative, entry in manifest.items():
            body = (RAW / relative).read_bytes()
            self.assertEqual(entry["bytes"], len(body), relative)
            self.assertEqual(entry["sha256"], hashlib.sha256(body).hexdigest(), relative)

    def test_manifest_urls(self):
        manifest = json.loads((RAW / "manifest.json").read_text())
        for name, cik in CIK.items():
            entry = manifest[f"sec/CIK{cik:010d}.json.gz"]
            self.assertEqual(
                entry["url"], f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
            )
        for name in fetch.DAMODARAN:
            self.assertTrue(manifest[f"damodaran/{name}.xls"]["url"].endswith(f"/{name}.xls"))
            self.assertTrue(manifest[f"damodaran/{name}.html"]["url"].endswith(f"/{name}.html"))

    def test_sec_files_are_for_the_named_firms(self):
        for name, cik in CIK.items():
            with gzip.open(RAW / "sec" / f"CIK{cik:010d}.json.gz") as file:
                facts = json.load(file)
            self.assertEqual(int(facts["cik"]), cik, name)
            self.assertEqual(facts["entityName"], ENTITY[name])

    def test_damodaran_files_are_january_2026(self):
        for name in fetch.DAMODARAN:
            page = (RAW / "damodaran" / f"{name}.html").read_text(encoding="utf-8")
            self.assertIn("January 2026", page, name)
            self.assertIn("</html>", page.lower(), f"{name}.html is cut off")

    def test_excel_files_hold_the_same_tables(self):
        """The Excel files list the same industries as the pages that build.py
        reads.
        """
        for name in fetch.DAMODARAN:
            xls = (RAW / "damodaran" / f"{name}.xls").read_bytes()
            self.assertTrue(xls.startswith(bytes.fromhex("D0CF11E0A1B11AE1")), name)
            industries = [row[0] for row in html_rows(name)[1:] if len(row) > 3]
            self.assertEqual(len(industries), 96, name)
            for industry in industries:
                self.assertTrue(
                    industry.encode("latin-1") in xls or industry.encode("utf-16-le") in xls,
                    f"{industry} missing from {name}.xls",
                )


# Tables in params/


class FinalTablesTest(unittest.TestCase):
    def test_tables_are_up_to_date(self):
        """Rebuilding the tables from data/raw/ gives the saved tables, byte for
        byte.
        """
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(build, "FINAL", Path(tmp)), contextlib.redirect_stdout(io.StringIO()):
                build.main()
            rebuilt = sorted(p.name for p in Path(tmp).iterdir())
            self.assertEqual(rebuilt, sorted(p.name for p in FINAL.glob("*.csv")))
            for name in rebuilt:
                self.assertEqual(
                    (Path(tmp) / name).read_bytes(),
                    (FINAL / name).read_bytes(),
                    f"params/{name} is out of date; run python source/calibration/build.py",
                )


class RevenueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = table("sec_revenue_quarterly.csv")
        cls.firms = by_firm(cls.rows)

    def test_reported_quarters_match_filings(self):
        for row in self.rows:
            if row["q4_derived"] == "True":
                continue
            with self.subTest(firm=row["firm"], end=row["end"]):
                found = raw_facts(row["firm"], REVENUE_TAGS, row["start"], row["end"])
                last = max(f["filed"] for f in found)
                self.assertEqual(row["filed"], last, "not the latest filing")
                match = [
                    f for f in found
                    if f["tag"] == row["concept"] and f["accn"] == row["accession"]
                    and f["filed"] == row["filed"] and f["form"] == row["form"]
                ]
                self.assertTrue(match, "no such fact in the filings")
                self.assertIn(round(float(row["revenue"]), 6), {round(f["val"] / 1e9, 6) for f in match})

    def test_derived_fourth_quarters_match_filings(self):
        """The fourth quarter is the fiscal year's revenue minus the year's
        first three quarters.
        """
        derived = [row for row in self.rows if row["q4_derived"] == "True"]
        self.assertGreater(len(derived), 70)
        for row in derived:
            with self.subTest(firm=row["firm"], end=row["end"]):
                end = D(row["end"])
                years = [
                    f for tag in REVENUE_TAGS
                    for f in us_gaap(row["firm"]).get(tag, {}).get("units", {}).get("USD", [])
                    if f["end"] == row["end"] and "start" in f
                    and 350 <= (end - D(f["start"])).days <= 380
                ]
                (year_start,) = {f["start"] for f in years}
                year = latest_value(row["firm"], REVENUE_TAGS, year_start, row["end"])
                quarters = [
                    (s, e) for s, e in {
                        (f["start"], f["end"]) for tag in REVENUE_TAGS
                        for f in us_gaap(row["firm"]).get(tag, {}).get("units", {}).get("USD", [])
                        if "start" in f
                    }
                    if year_start <= s and D(e) < D(row["start"])
                    and 80 <= (D(e) - D(s)).days <= 100
                ]
                self.assertEqual(len(quarters), 3)
                first_three = sum(latest_value(row["firm"], REVENUE_TAGS, s, e) for s, e in quarters)
                self.assertAlmostEqual(float(row["revenue"]), year - first_three, places=5)

    def test_mistagged_fourth_quarters_are_recorded(self):
        """Each 10-K tag that disagrees with the derived fourth quarter is kept.

        These tags are the only ones kept. They are Oracle's tags for full
        years, and AMD's fourth quarter of 2016 from before ASC 606.
        """
        flagged = {(r["firm"], r["end"]) for r in self.rows if r["q4_reported"] != ""}
        self.assertEqual(
            flagged,
            {("Oracle", f"{year}-05-31") for year in range(2018, 2023)} | {("AMD", "2016-12-31")},
        )
        for row in self.rows:
            if row["q4_reported"] == "":
                continue
            values = {
                round(f["val"] / 1e9, 6)
                for f in raw_facts(row["firm"], REVENUE_TAGS, row["start"], row["end"])
            }
            self.assertIn(round(float(row["q4_reported"]), 6), values)
            # Oracle's reported fourth quarter is the revenue of the whole year, which is
            # about four quarters of revenue.
            if row["firm"] == "Oracle":
                self.assertGreater(float(row["q4_reported"]), 3 * float(row["revenue"]))

    def test_series_are_unbroken_and_labelled(self):
        lengths = {name: len(rows) for name, rows in self.firms.items()}
        self.assertEqual(lengths, {**{n: 41 for n in CALIBRATED}, "Broadcom": 39, "CoreWeave": 11})
        for name, rows in self.firms.items():
            with self.subTest(firm=name):
                self.assertTrue(LATEST <= D(rows[-1]["end"]) <= CUTOFF)
                for a, b in zip(rows, rows[1:]):
                    self.assertEqual(D(b["start"]), D(a["end"]) + dt.timedelta(days=1))
                    qa, qb = int(a["fiscal_quarter"]), int(b["fiscal_quarter"])
                    self.assertEqual(qb, qa % 4 + 1)
                    self.assertEqual(int(b["fiscal_year"]), int(a["fiscal_year"]) + (qb == 1))
                for row in rows:
                    self.assertTrue(80 <= (D(row["end"]) - D(row["start"])).days <= 100)

    def test_fiscal_years_match_filings(self):
        """Each full fiscal year in the table is a reported fiscal year.

        Each such year ends in the calendar year after which it is named, and
        its quarters add up to the year's value.
        """
        checked = 0
        for name, rows in self.firms.items():
            years = defaultdict(list)
            for row in rows:
                years[row["fiscal_year"]].append(row)
            for label, quarters in years.items():
                if len(quarters) < 4:
                    continue
                start, end = quarters[0]["start"], quarters[-1]["end"]
                with self.subTest(firm=name, fiscal_year=label):
                    self.assertEqual(D(end).year, int(label))
                    total = latest_value(name, REVENUE_TAGS, start, end)
                    self.assertAlmostEqual(sum(float(q["revenue"]) for q in quarters), total, places=5)
                    checked += 1
        self.assertGreater(checked, 70)

    def test_no_implausible_jumps(self):
        """No quarter's revenue is more than 2.5 times, or less than 1/2.5
        times, the revenue of the quarter before.

        Oracle's tags for full years would have been 3.5 times.
        """
        for name, rows in self.firms.items():
            for a, b in zip(rows, rows[1:]):
                change = abs(math.log(float(b["revenue"]) / float(a["revenue"])))
                self.assertLess(change, math.log(2.5), f"{name} {b['end']}")


class OperatingIncomeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = table("sec_operating_income_quarterly.csv")
        cls.firms = by_firm(cls.rows)
        cls.revenue = by_firm(table("sec_revenue_quarterly.csv"))

    def test_same_quarters_as_revenue(self):
        """The table has the same quarters as revenue, matched by end date, with
        the same fiscal labels.
        """
        self.assertEqual(sorted(self.firms), sorted(self.revenue))
        for name, rows in self.firms.items():
            with self.subTest(firm=name):
                label = lambda r: (r["end"], r["fiscal_year"], r["fiscal_quarter"])  # noqa: E731
                self.assertEqual([label(r) for r in rows], [label(r) for r in self.revenue[name]])

    def test_reported_quarters_match_filings(self):
        for row in self.rows:
            if row["q4_derived"] == "True":
                continue
            with self.subTest(firm=row["firm"], end=row["end"]):
                value = latest_value(row["firm"], OPERATING_INCOME_TAGS, row["start"], row["end"])
                self.assertAlmostEqual(float(row["operating_income"]), value, places=6)

    def test_derived_fourth_quarters_match_filings(self):
        """The fourth quarter is the fiscal year's operating income minus the
        year's first three quarters.
        """
        derived = [row for row in self.rows if row["q4_derived"] == "True"]
        self.assertGreater(len(derived), 70)
        for row in derived:
            with self.subTest(firm=row["firm"], end=row["end"]):
                facts = us_gaap(row["firm"])["OperatingIncomeLoss"]["units"]["USD"]
                periods = {(f["start"], f["end"]) for f in facts if "start" in f}
                (year_start,) = {
                    s for s, e in periods
                    if e == row["end"] and 350 <= (D(e) - D(s)).days <= 380
                }
                quarters = [
                    (s, e) for s, e in periods
                    if year_start <= s and D(e) < D(row["start"])
                    and 80 <= (D(e) - D(s)).days <= 100
                ]
                self.assertEqual(len(quarters), 3)
                year = latest_value(row["firm"], OPERATING_INCOME_TAGS, year_start, row["end"])
                first_three = sum(
                    latest_value(row["firm"], OPERATING_INCOME_TAGS, s, e) for s, e in quarters
                )
                self.assertAlmostEqual(float(row["operating_income"]), year - first_three, places=5)

    def test_disagreeing_fourth_quarters_are_recorded(self):
        """Each 10-K tag that disagrees with the derived fourth quarter is kept.

        These tags are the only ones kept, and both are from before the 5-year
        sample. The first is Broadcom's fourth quarter of 2017, from before
        Broadcom restated the year. The second is AMD's fourth quarter of 2016,
        which is a loss of a few million dollars.
        """
        flagged = {(r["firm"], r["end"]) for r in self.rows if r["q4_reported"] != ""}
        self.assertEqual(flagged, {("Broadcom", "2017-10-29"), ("AMD", "2016-12-31")})
        for row in self.rows:
            if row["q4_reported"] != "":
                values = {
                    round(f["val"] / 1e9, 6)
                    for f in raw_facts(row["firm"], OPERATING_INCOME_TAGS, row["start"], row["end"])
                }
                self.assertIn(round(float(row["q4_reported"]), 6), values)


class BalanceSheetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {row["firm"]: row for row in table("sec_balance_sheet.csv")}

    def test_firms(self):
        self.assertEqual(sorted(self.rows), sorted(CALIBRATED))

    def test_values_match_filings(self):
        for name, row in self.rows.items():
            with self.subTest(firm=name):
                end = row["end"]
                self.assertTrue(LATEST <= D(end) <= CUTOFF)
                dates = {
                    f["end"] for f in us_gaap(name)["Assets"]["units"]["USD"]
                    if "start" not in f and D(f["end"]) <= CUTOFF
                }
                self.assertEqual(end, max(dates), "not the latest balance sheet")
                cash = latest_value(name, ["CashAndCashEquivalentsAtCarryingValue"], None, end)
                assets = latest_value(name, ["Assets"], None, end)
                self.assertAlmostEqual(float(row["cash_and_equivalents"]), cash, places=6)
                self.assertAlmostEqual(float(row["total_assets"]), assets, places=6)
                tags = [t for t in SECURITIES_TAGS if raw_facts(name, [t], None, end)]
                if row["securities_concept"]:
                    self.assertEqual(row["securities_concept"], tags[0])
                    securities = latest_value(name, [tags[0]], None, end)
                else:
                    self.assertEqual(tags, [])
                    securities = 0.0
                self.assertAlmostEqual(float(row["securities"]), securities, places=6)
                self.assertAlmostEqual(float(row["cash"]), cash + securities, places=5)

    def test_cash_matches_reported_totals(self):
        """A firm may report cash plus short-term investments as a single line.

        Where it does, that line equals the sum of the two parts.
        """
        tag = "CashCashEquivalentsAndShortTermInvestments"
        checked = []
        for name, row in self.rows.items():
            if raw_facts(name, [tag], None, row["end"]):
                total = latest_value(name, [tag], None, row["end"])
                self.assertAlmostEqual(float(row["cash"]), total, places=5, msg=name)
                checked.append(name)
        self.assertEqual(sorted(checked), ["Alphabet", "Microsoft"])

    def test_securities_tags(self):
        self.assertEqual(
            {name: row["securities_concept"] for name, row in self.rows.items()},
            {
                "Amazon": "MarketableSecuritiesCurrent",
                "Alphabet": "MarketableSecuritiesCurrent",
                "Microsoft": "ShortTermInvestments",
                "Nvidia": "DebtSecuritiesCurrent",
                "Meta": "MarketableSecuritiesCurrent",
                "Broadcom": "",
                "Oracle": "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                "AMD": "ShortTermInvestments",
            },
        )


class RdTest(unittest.TestCase):
    def test_values_match_filings(self):
        rows = {row["firm"]: row for row in table("sec_rd_annual.csv")}
        self.assertEqual(sorted(rows), sorted(set(CALIBRATED) - {"Amazon"}))
        for name, row in rows.items():
            with self.subTest(firm=name):
                self.assertLessEqual(D(row["end"]), CUTOFF)
                self.assertGreater(D(row["end"]), CUTOFF - dt.timedelta(days=366))
                self.assertEqual(int(row["fiscal_year"]), D(row["end"]).year)
                rd = latest_value(name, [row["concept"]], row["start"], row["end"])
                revenue = latest_value(name, REVENUE_TAGS, row["start"], row["end"])
                self.assertAlmostEqual(float(row["rd"]), rd, places=6)
                self.assertAlmostEqual(float(row["revenue"]), revenue, places=6)
                self.assertAlmostEqual(float(row["rd_share"]), rd / revenue, places=6)

    def test_amazon_reports_no_rd(self):
        gaap = us_gaap("Amazon")
        self.assertFalse([t for t in gaap if t.startswith("ResearchAndDevelopmentExpense")])


class DamodaranTest(unittest.TestCase):
    def test_tables_match_pages(self):
        """Every cell of every saved table equals the corresponding cell on the
        page.
        """
        for name in fetch.DAMODARAN:
            with self.subTest(dataset=name):
                header, *body = html_rows(name)
                body = [r for r in body if len(r) == len(header)]
                with open(FINAL / f"damodaran_{name.replace('&', '').lower()}.csv") as file:
                    saved = list(csv.reader(file))
                self.assertEqual(saved[0], header)
                self.assertEqual(len(saved) - 1, len(body))
                for page_row, saved_row in zip(body, saved[1:]):
                    self.assertEqual(saved_row[0], page_row[0])
                    for page_cell, saved_cell in zip(page_row[1:], saved_row[1:]):
                        if page_cell == "NA":  # Damodaran's missing values are stored as text.
                            self.assertEqual(saved_cell, "NA")
                            continue
                        self.assertTrue(
                            math.isclose(page_number(page_cell), float(saved_cell), abs_tol=1e-9),
                            f"{page_row[0]}: page {page_cell}, saved {saved_cell}",
                        )

    def test_cited_industries_present(self):
        for name in fetch.DAMODARAN:
            industries = {r[0] for r in html_rows(name)}
            for industry in INDUSTRIES:
                self.assertIn(industry, industries, name)


class CalibrationFirmsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.firms = {row["firm"]: row for row in table("calibration_firms.csv")}
        cls.revenue = by_firm(table("sec_revenue_quarterly.csv"))
        cls.sheets = {row["firm"]: row for row in table("sec_balance_sheet.csv")}
        cls.rd = {row["firm"]: row for row in table("sec_rd_annual.csv")}

    def test_firms(self):
        self.assertEqual(list(self.firms), CALIBRATED)  # The firms are sorted by revenue.

    def test_revenue_and_cash(self):
        for name, row in self.firms.items():
            with self.subTest(firm=name):
                recent = self.revenue[name][-4:]
                revenue = statistics.fmean(float(r["revenue"]) for r in recent)
                self.assertAlmostEqual(float(row["revenue"]), revenue, places=5)
                self.assertEqual(row["first_quarter_end"], recent[0]["end"])
                self.assertEqual(row["last_quarter_end"], recent[-1]["end"])
                self.assertTrue(D("2025-10-01") <= D(recent[0]["end"]))
                sheet = self.sheets[name]
                self.assertEqual(row["balance_sheet_date"], sheet["end"])
                self.assertEqual(row["cash"], sheet["cash"])
                cash = float(sheet["cash"])
                self.assertAlmostEqual(float(row["cash_to_revenue"]), cash / revenue, places=5)
                self.assertAlmostEqual(
                    float(row["cash_to_assets"]), cash / float(sheet["total_assets"]), places=5
                )
                rd = self.rd.get(name, {}).get("rd_share", "")
                self.assertEqual(row["rd_share"], rd)

    @staticmethod
    def least_squares(levels: np.ndarray, quarters: np.ndarray) -> tuple[float, float]:
        """Return g and sigma, with the seasonal means fitted as dummy
        variables.
        """
        x = np.diff(np.log(levels))
        dummies = (quarters[1:, None] == np.arange(1, 5)).astype(float)
        beta, *_ = np.linalg.lstsq(dummies, x, rcond=None)
        residual = x - dummies @ beta
        sigma = math.sqrt(residual @ residual / (len(x) - 4))
        return x.mean() + sigma**2 / 2, sigma

    @staticmethod
    def annual(levels: np.ndarray) -> tuple[float, float]:
        y = np.log(levels[4:] / levels[:-4])
        sigma = y.std(ddof=1)
        return (y.mean() + sigma**2 / 2) / 4, sigma / 2

    def test_growth_and_volatility(self):
        """build.py's estimates agree with a least-squares fit of the seasonal
        means.

        This holds for the 5-year sample and for the 7-year and 10-year checks.
        """
        for name, row in self.firms.items():
            rows = self.revenue[name]
            for years, suffix in [(5, ""), (7, "_7y"), (10, "_10y")]:
                with self.subTest(firm=name, years=years):
                    n = 4 * years + 1
                    if len(rows) < n:
                        self.assertEqual(row[f"g{suffix}"], "")
                        self.assertEqual(name, "Broadcom")
                        continue
                    sample = rows[-n:]
                    levels = np.array([float(r["revenue"]) for r in sample])
                    quarters = np.array([int(r["fiscal_quarter"]) for r in sample])
                    g, sigma = self.least_squares(levels, quarters)
                    self.assertAlmostEqual(float(row[f"g{suffix}"]), g, places=6)
                    self.assertAlmostEqual(float(row[f"sigma{suffix}"]), sigma, places=6)
                    g, sigma = self.annual(levels)
                    self.assertAlmostEqual(float(row[f"g_annual_method{suffix}"]), g, places=6)
                    self.assertAlmostEqual(float(row[f"sigma_annual_method{suffix}"]), sigma, places=6)
            self.assertAlmostEqual(
                float(row["annual_growth"]), math.exp(4 * float(row["g"])) - 1, places=5
            )

    def test_margin_and_cost_elasticity(self):
        """The operating margin over the last four quarters, and the
        elasticities of costs, over the 5-year sample.

        The elasticities agree with a least-squares fit with dummy variables for
        quarters, and with numpy's polyfit.
        """
        income = by_firm(table("sec_operating_income_quarterly.csv"))
        for name, row in self.firms.items():
            with self.subTest(firm=name):
                sample = self.revenue[name][-21:]
                by_end = {r["end"]: float(r["operating_income"]) for r in income[name]}
                revenue = np.array([float(r["revenue"]) for r in sample])
                operating_income = np.array([by_end[r["end"]] for r in sample])
                margin = operating_income[-4:].sum() / revenue[-4:].sum()
                self.assertAlmostEqual(float(row["operating_margin"]), margin, places=5)
                cost = revenue - operating_income
                quarters = np.array([int(r["fiscal_quarter"]) for r in sample])
                dummies = (quarters[1:, None] == np.arange(1, 5)).astype(float)
                x, y = np.diff(np.log(revenue)), np.diff(np.log(cost))
                beta, *_ = np.linalg.lstsq(np.column_stack([x, dummies]), y, rcond=None)
                self.assertAlmostEqual(float(row["cost_elasticity"]), beta[0], places=5)
                annual = np.polyfit(np.log(revenue[4:] / revenue[:-4]), np.log(cost[4:] / cost[:-4]), 1)
                self.assertAlmostEqual(float(row["cost_elasticity_annual_method"]), annual[0], places=5)


class CalibrationSummaryTest(unittest.TestCase):
    def test_summary(self):
        firms = table("calibration_firms.csv")
        rows = {row["basis"]: row for row in table("calibration.csv")}
        constants = model_constants()
        revenue = [float(r["revenue"]) for r in firms]
        cost = 1 - median(r["operating_margin"] for r in firms)
        elasticity = median(r["cost_elasticity"] for r in firms)
        elasticity_annual = median(r["cost_elasticity_annual_method"] for r in firms)
        expected = {
            "mean revenue over the last four quarters": ("MEAN_REVENUE", statistics.fmean(revenue)),
            "standard deviation of log revenue": (
                "REVENUE_SPREAD", statistics.stdev(math.log(r) for r in revenue)),
            "4 x EV/Sales, semiconductors": (
                "REVENUE_MULTIPLE", 4 * damodaran("psdata", "Semiconductor", "EV/Sales")),
            "4 x EV/Sales, system and application software": (
                "REVENUE_MULTIPLE",
                4 * damodaran("psdata", "Software (System & Application)", "EV/Sales")),
            "median g, seasonally adjusted quarterly growth, 5 years": (
                "GROWTH", median(r["g"] for r in firms)),
            "median g, annual growth, 5 years": (
                "GROWTH", median(r["g_annual_method"] for r in firms)),
            "median sigma, seasonally adjusted quarterly growth, 5 years": (
                "VOLATILITY", median(r["sigma"] for r in firms)),
            "median sigma, annual growth, 5 years": (
                "VOLATILITY", median(r["sigma_annual_method"] for r in firms)),
            "mean cash and short-term marketable securities": (
                "START_CASH", statistics.fmean(float(r["cash"]) for r in firms)),
            "median cash / quarterly revenue": ("", median(r["cash_to_revenue"] for r in firms)),
            "median cash / total assets": ("", median(r["cash_to_assets"] for r in firms)),
            "median R&D / revenue, latest fiscal year": ("", median(r["rd_share"] for r in firms)),
            "median cost elasticity x (1 - median operating margin), seasonally adjusted "
            "quarterly growth, 5 years": ("COST_SHARE", elasticity * cost),
            "median cost elasticity x (1 - median operating margin), annual growth, 5 years": (
                "COST_SHARE", elasticity_annual * cost),
            "(1 - median cost elasticity) x (1 - median operating margin), seasonally adjusted "
            "quarterly growth, 5 years": ("FIXED_COST_SHARE", (1 - elasticity) * cost),
            "(1 - median cost elasticity) x (1 - median operating margin), annual growth, "
            "5 years": ("FIXED_COST_SHARE", (1 - elasticity_annual) * cost),
            "median operating margin, last four quarters": ("", 1 - cost),
            "median cost elasticity, seasonally adjusted quarterly growth, 5 years": (
                "", elasticity),
            "median cost elasticity, annual growth, 5 years": ("", elasticity_annual),
        }
        for basis, (constant, value) in expected.items():
            with self.subTest(basis=basis):
                row = rows[basis]
                self.assertEqual(row["constant"], constant)
                self.assertAlmostEqual(float(row["data"]), value, places=5)
                if constant:
                    self.assertEqual(float(row["model"]), constants[constant])
        for basis, row in rows.items():
            if basis.startswith("Damodaran "):
                dataset, rest = basis.removeprefix("Damodaran ").split(": ", 1)
                column, industry = rest.rsplit(", ", 1)
                self.assertAlmostEqual(float(row["data"]), damodaran(dataset, industry, column))


# The report and economy.py


class ReportTest(unittest.TestCase):
    """The figures in the Calibration section of the technical annex, in
    calibration.qmd, follow from the data.
    """

    # The report rounded Meta's two parts (11.22 + 71.23) before adding them.
    KNOWN = {("Meta", "cash"): 82.5}

    @classmethod
    def setUpClass(cls):
        cls.text = REPORT.read_text()
        cls.firms = {row["firm"]: row for row in table("calibration_firms.csv")}
        cls.balance = table("sec_balance_sheet.csv")
        cls.rd = table("sec_rd_annual.csv")

    def report_rows(self, label: str) -> dict[str, list[str]]:
        """Return the firm rows and the median rows of the table captioned
        ``{#label ...}``.
        """
        lines = self.text.splitlines()
        (caption,) = [i for i, line in enumerate(lines) if "{#" + label + " " in line]
        start = caption - 1
        while not lines[start].strip():
            start -= 1
        rows = {}
        while lines[start].startswith("|"):
            parts = [p.strip() for p in lines[start].strip().strip("|").split("|")]
            if parts[0] in (*CALIBRATED, "Median"):
                rows[parts[0]] = parts[1:]
            start -= 1
        return rows

    def check(self, label, reported: str, value: float):
        """Check that ``value`` rounds to ``reported``, as written in the
        report.
        """
        percent = reported.endswith("%")
        number = reported.rstrip("%")
        decimals = len(number.split(".")[1]) if "." in number else 0
        shown = round(100 * value if percent else value, decimals)
        self.assertEqual(shown, float(number), f"{label}: report {reported}, data {value}")

    def test_firm_table(self):
        rows = self.report_rows("tbl-firms")
        self.assertEqual(sorted(rows), sorted([*CALIBRATED, "Median"]))
        columns = ["revenue", "g", "sigma", "annual_growth"]
        for name, cells in rows.items():
            for column, reported in zip(columns, cells):
                if name == "Median":
                    value = median(f[column] for f in self.firms.values())
                else:
                    value = float(self.firms[name][column])
                self.check(f"{name} {column}", reported, value)

    def test_cash_table(self):
        rows = self.report_rows("tbl-cash")
        self.assertEqual(sorted(rows), sorted([*CALIBRATED, "Median"]))
        columns = ["cash", "cash_to_revenue", "cash_to_assets"]
        for name, cells in rows.items():
            for column, reported in zip(columns, cells):
                if name == "Median":
                    value = median(f[column] for f in self.firms.values())
                else:
                    value = float(self.firms[name][column])
                if (name, column) in self.KNOWN:
                    self.assertEqual(float(reported), self.KNOWN[(name, column)])
                    self.assertAlmostEqual(value, float(reported), delta=0.06)
                    continue
                self.check(f"{name} {column}", reported, value)

    def test_cost_table(self):
        rows = self.report_rows("tbl-costs")
        self.assertEqual(sorted(rows), sorted([*CALIBRATED, "Median"]))
        columns = ["operating_margin", "cost_elasticity", "cost_elasticity_annual_method"]
        for name, cells in rows.items():
            self.assertEqual(len(cells), len(columns), name)
            for column, reported in zip(columns, cells):
                if name == "Median":
                    value = median(f[column] for f in self.firms.values())
                else:
                    value = float(self.firms[name][column])
                self.check(f"{name} {column}", reported, value)

    def test_text_figures(self):
        firms = list(self.firms.values())
        cash = sum(float(r["cash"]) for r in self.balance)
        semi, software = "Semiconductor", "Software (System & Application)"
        growth = "Expected Growth in Revenues - Next 5 years"
        constants = model_constants()
        c, f = constants["COST_SHARE"], constants["FIXED_COST_SHARE"]
        margin = 1 - c - f
        margins = [float(firm["operating_margin"]) for firm in firms]
        figures = [
            ("standard deviation of log revenue", "1.00",
             statistics.stdev(math.log(float(f["revenue"])) for f in firms)),
            ("EV/Sales, semiconductors", "15.70", damodaran("psdata", semi, "EV/Sales")),
            ("EV/Sales, software", "11.41", damodaran("psdata", software, "EV/Sales")),
            ("EV/Sales, market", "3.97", damodaran("psdata", "Total Market", "EV/Sales")),
            ("M_k, semiconductors", "63", 4 * damodaran("psdata", semi, "EV/Sales")),
            ("M_k, software", "46", 4 * damodaran("psdata", software, "EV/Sales")),
            ("M_k, market", "16", 4 * damodaran("psdata", "Total Market", "EV/Sales")),
            ("cost of capital, semiconductors", "10.55%", damodaran("wacc", semi, "Cost of Capital")),
            ("cost of capital, software", "9.34%", damodaran("wacc", software, "Cost of Capital")),
            ("quarterly cost of capital, semiconductors", "0.025",
             math.log(1 + damodaran("wacc", semi, "Cost of Capital")) / 4),
            ("quarterly cost of capital, software", "0.022",
             math.log(1 + damodaran("wacc", software, "Cost of Capital")) / 4),
            ("initial operating margin of an asset", "0.3", margin, "f_k = 0.3$"),
            ("long-run growth, semiconductors", "0.019",
             math.log(1 + damodaran("wacc", semi, "Cost of Capital")) / 4
             - margin / constants["REVENUE_MULTIPLE"], "0.019 per quarter"),
            ("long-run growth, software", "0.016",
             math.log(1 + damodaran("wacc", software, "Cost of Capital")) / 4
             - margin / constants["REVENUE_MULTIPLE"], "of 0.016 to"),
            ("expected growth, semiconductors", "11.71%", damodaran("histgr", semi, growth)),
            ("expected growth, software", "12.33%", damodaran("histgr", software, growth)),
            ("quarterly expected growth, semiconductors", "0.028",
             math.log(1 + damodaran("histgr", semi, growth)) / 4),
            ("quarterly expected growth, software", "0.029",
             math.log(1 + damodaran("histgr", software, growth)) / 4),
            ("median unadjusted quarterly sigma", "0.087", self.unadjusted_sigma()),
            ("median g, annual method", "0.038", median(f["g_annual_method"] for f in firms)),
            ("median sigma, annual method", "0.040", median(f["sigma_annual_method"] for f in firms)),
            ("lowest sigma, 7 and 10 years", "0.042", min(self.check_sigmas())),
            ("highest sigma, 7 and 10 years", "0.056", max(self.check_sigmas())),
            ("lowest operating margin (Amazon)", "0.13", min(margins), "0.13 for Amazon"),
            ("highest operating margin (Nvidia)", "0.65", max(margins), "to 0.65 for"),
            ("median operating margin", "0.33", median(margins), "median of 0.33"),
            ("median cost elasticity, quarterly", "0.80",
             median(firm["cost_elasticity"] for firm in firms), "0.80 from quarterly"),
            ("median cost elasticity, annual", "0.65",
             median(firm["cost_elasticity_annual_method"] for firm in firms), "0.65 from annual"),
            ("Meta's quarterly cost elasticity", "0.04",
             float(self.firms["Meta"]["cost_elasticity"]), "elasticity of 0.04"),
            ("variable share of costs", "0.71", c / (c + f), "costs, 0.71,"),
            ("operating leverage", "1.7", (1 - c) / margin, "\\approx 1.7$"),
            ("break-even revenue", "0.4", f / (1 - c), "(1 - c_k) = 0.4$"),
            ("cash/assets, semiconductors", "8.5%", damodaran("cash", semi, "Cash/Total Assets")),
            ("cash/assets, software", "8.4%", damodaran("cash", software, "Cash/Total Assets")),
            ("cash/assets, market", "5.8%", damodaran("cash", "Total Market", "Cash/Total Assets")),
            ("cash/assets, eight firms together", "15%",
             cash / sum(float(r["total_assets"]) for r in self.balance)),
            ("cash/annual revenue, eight firms together", "28%",
             cash / (4 * sum(float(f["revenue"]) for f in firms))),
            ("cash/revenue, semiconductors", "16%", damodaran("cash", semi, "Cash/Revenues")),
            ("cash/revenue, software", "21%", damodaran("cash", software, "Cash/Revenues")),
            ("cash/revenue, market", "19%", damodaran("cash", "Total Market", "Cash/Revenues")),
            ("median R&D share of the firms", "15.3%", median(r["rd_share"] for r in self.rd)),
            ("R&D share, semiconductors", "15.4%",
             damodaran("R&D", semi, "Current R&D as % of Revenue")),
            ("R&D share, software", "16.0%",
             damodaran("R&D", software, "Current R&D as % of Revenue")),
            ("R&D share, market", "3.7%",
             damodaran("R&D", "Total Market", "Current R&D as % of Revenue")),
        ]
        # A figure that is short enough to occur elsewhere in the text also gives the
        # context in which it appears.
        for label, reported, value, *context in figures:
            with self.subTest(figure=label):
                written = context[0] if context else reported
                self.assertIn(reported, written)
                self.assertIn(written, self.text, f"{written} is no longer in the report")
                self.check(label, reported, value)
        # The report says "The seven that report research and development".
        self.assertEqual(len(self.rd), 7)
        self.assertEqual(min(self.firms, key=lambda n: float(self.firms[n]["operating_margin"])), "Amazon")
        self.assertEqual(max(self.firms, key=lambda n: float(self.firms[n]["operating_margin"])), "Nvidia")
        above_one = [
            name for name, firm in self.firms.items()
            if min(float(firm["cost_elasticity"]), float(firm["cost_elasticity_annual_method"])) > 1
        ]
        # The report says "above 1 ... with both methods".
        self.assertEqual(above_one, ["Amazon", "Broadcom", "Oracle"])

    def unadjusted_sigma(self) -> float:
        revenue = by_firm(table("sec_revenue_quarterly.csv"))
        sigmas = []
        for name in CALIBRATED:
            levels = [float(r["revenue"]) for r in revenue[name][-21:]]
            sigmas.append(statistics.stdev(math.log(b / a) for a, b in zip(levels, levels[1:])))
        return statistics.median(sigmas)

    def check_sigmas(self) -> list[float]:
        firms = self.firms.values()
        return [
            median(f[column] for f in firms)
            for column in ["sigma_7y", "sigma_annual_method_7y", "sigma_10y",
                           "sigma_annual_method_10y"]
        ]

    def test_calibration_table_matches_model(self):
        """The Value column of tbl-calibration is the constant in economy.py."""
        constants = model_constants()
        pattern = re.compile(r"\| `([A-Z_]+)` \| ([0-9.]+) \|")
        found = dict(pattern.findall(self.text))
        self.assertEqual(
            sorted(found),
            sorted(["MEAN_REVENUE", "REVENUE_SPREAD", "REVENUE_MULTIPLE", "GROWTH",
                    "VOLATILITY", "COST_SHARE", "FIXED_COST_SHARE", "START_CASH"]),
        )
        for name, value in found.items():
            self.assertEqual(float(value), constants[name], name)


class ModelConstantsTest(unittest.TestCase):
    """The calibrated constants in economy.py follow from the data, as the report
    describes.
    """

    @classmethod
    def setUpClass(cls):
        cls.model = model_constants()
        cls.firms = table("calibration_firms.csv")
        cls.revenue = [float(f["revenue"]) for f in cls.firms]

    def test_mean_revenue(self):
        """MEAN_REVENUE is the mean revenue of the eight firms."""
        self.assertEqual(self.model["MEAN_REVENUE"], round(statistics.fmean(self.revenue)))

    def test_revenue_spread(self):
        """REVENUE_SPREAD is the standard deviation of the firms' log revenue.
        """
        spread = statistics.stdev(math.log(r) for r in self.revenue)
        self.assertEqual(self.model["REVENUE_SPREAD"], round(spread, 1))

    def test_revenue_multiple(self):
        """REVENUE_MULTIPLE lies between four times the EV/Sales of software
        firms and four times the EV/Sales of semiconductor firms.
        """
        software = 4 * damodaran("psdata", "Software (System & Application)", "EV/Sales")
        semi = 4 * damodaran("psdata", "Semiconductor", "EV/Sales")
        self.assertTrue(software <= self.model["REVENUE_MULTIPLE"] <= semi)

    def test_growth(self):
        """GROWTH is below the firms' median growth.

        GROWTH is also no lower than analysts' expected growth for software and
        semiconductor firms.
        """
        median_g = median(f["g"] for f in self.firms)
        growth = "Expected Growth in Revenues - Next 5 years"
        analysts = [
            math.log(1 + damodaran("histgr", industry, growth)) / 4
            for industry in ["Semiconductor", "Software (System & Application)"]
        ]
        self.assertTrue(min(analysts) <= self.model["GROWTH"] < median_g)

    def test_volatility(self):
        """VOLATILITY is within the range of the estimates.

        The range runs from the 5-year median from quarterly growth up to the
        largest of the longer checks.
        """
        firms = self.firms
        low = median(f["sigma"] for f in firms)
        high = max(
            median(f[c] for f in firms)
            for c in ["sigma_annual_method", "sigma_7y", "sigma_annual_method_7y",
                      "sigma_10y", "sigma_annual_method_10y"]
        )
        self.assertTrue(low <= self.model["VOLATILITY"] <= high)

    def test_start_cash(self):
        """START_CASH is the mean cash of the eight firms, which is about 1.1
        times mean revenue.
        """
        cash = statistics.fmean(float(f["cash"]) for f in self.firms)
        self.assertEqual(self.model["START_CASH"], round(cash))
        self.assertEqual(round(self.model["START_CASH"] / self.model["MEAN_REVENUE"], 1), 1.1)

    def test_costs(self):
        """Costs start at one minus the firms' median operating margin, rounded
        to 0.1.

        The variable share of costs lies between the median elasticities of
        costs to revenue from quarterly growth and from annual growth.
        """
        margin = median(f["operating_margin"] for f in self.firms)
        total = self.model["COST_SHARE"] + self.model["FIXED_COST_SHARE"]
        self.assertAlmostEqual(total, 1 - round(margin, 1))
        elasticities = [
            median(f[c] for f in self.firms)
            for c in ["cost_elasticity", "cost_elasticity_annual_method"]
        ]
        self.assertTrue(min(elasticities) <= self.model["COST_SHARE"] / total <= max(elasticities))

