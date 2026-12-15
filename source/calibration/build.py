"""Build the calibration tables in data/params/ from the raw files that fetch.py
saved.

Run the script from the repository root, after running fetch.py:

    python source/calibration/build.py

The script needs only the standard library. It reads nothing but data/raw/ and
source/model/economy.py, and it writes the following files to data/params/.

- sec_revenue_quarterly.csv holds each firm's quarterly revenue, as far back as
  the longest sample of 10 years goes.
- sec_operating_income_quarterly.csv holds each firm's quarterly operating
  income, over the same quarters.
- sec_balance_sheet.csv holds each firm's cash and total assets at its latest
  balance sheet.
- sec_rd_annual.csv holds research and development spending in each firm's
  latest fiscal year.
- damodaran_<dataset>.csv holds Damodaran's industry tables, with one file for
  each dataset.
- calibration_firms.csv holds the estimates for each firm, which are the
  report's tbl-firms and tbl-cash.
- calibration.csv holds each calibrated constant in economy.py, next to the value
  that the data give.

Money is in billions of US dollars, and percentages are stored as fractions.
"""

from __future__ import annotations

import ast
import csv
import datetime as dt
import gzip
import json
import math
import statistics
from html.parser import HTMLParser
from pathlib import Path

from fetch import DAMODARAN, FIRMS, RAW, ROOT

FINAL = ROOT / "data" / "params"
ECONOMY = ROOT / "source" / "model" / "economy.py"

CUTOFF = dt.date(2026, 9, 30)  # The last quarter used ends on or before this date.
LEVEL_QUARTERS = 4  # Revenue is the mean over this many recent quarters.
YEARS = 5  # Length of the sample for growth and volatility, in years.
CHECK_YEARS = (7, 10)  # Lengths of longer samples, in years, used as a check.
SAVED_QUARTERS = 4 * max(YEARS, *CHECK_YEARS) + 1  # Quarters in the longest sample.
EXCLUDED = {"CRWV"}  # CoreWeave is left out, because its history is too short.
BILLION = 1e9

# Firms tagged total revenue with each of these tags in some year. For each
# period, the most recently filed value is used, whichever tag it carries.
REVENUE = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
]
CASH = "CashAndCashEquivalentsAtCarryingValue"
# Tags for short-term marketable securities. Each firm uses one of these tags.
SECURITIES = [
    "MarketableSecuritiesCurrent",
    "ShortTermInvestments",
    "DebtSecuritiesCurrent",  # Used by Nvidia.
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent",  # Used by Oracle.
]
ASSETS = "Assets"
RD = [
    "ResearchAndDevelopmentExpense",
    "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
]
# The tag for revenue minus operating costs. All eight firms use this tag.
OPERATING_INCOME = ["OperatingIncomeLoss"]
# The rows of Damodaran's tables that the report cites.
INDUSTRIES = ["Semiconductor", "Software (System & Application)", "Total Market"]


# SEC company facts


def load_facts(cik: int) -> dict:
    with gzip.open(RAW / "sec" / f"CIK{cik:010d}.json.gz") as file:
        return json.load(file)["facts"]["us-gaap"]


def date(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def latest_facts(facts: dict, concepts: list[str], *, instant: bool) -> dict:
    """Return the most recently filed fact for each period, across ``concepts``.

    For an ``instant`` fact, such as a balance sheet figure, a period is an end
    date. For any other fact, a period is a pair of a start date and an end
    date. Companies restate earlier periods in later filings, for example when
    they adopt a new accounting standard. Taking the latest filing therefore
    keeps a series on a single basis. A tie goes to the concept that comes
    earlier in ``concepts``.
    """
    best: dict = {}
    for rank, concept in enumerate(concepts):
        for fact in facts.get(concept, {}).get("units", {}).get("USD", []):
            if ("start" not in fact) != instant:
                continue
            if instant:
                period = date(fact["end"])
            else:
                period = (date(fact["start"]), date(fact["end"]))
            key = (fact["filed"], -rank)
            if period not in best or key > best[period][0]:
                best[period] = (key, {**fact, "concept": concept})
    return {period: fact for period, (_, fact) in best.items()}


def is_quarter(start: dt.date, end: dt.date) -> bool:
    return 80 <= (end - start).days <= 100


def is_year(start: dt.date, end: dt.date) -> bool:
    return 350 <= (end - start).days <= 380


def fiscal_label(end: dt.date, years: list[tuple[dt.date, dt.date]]) -> tuple[int, int]:
    """Return the fiscal year and quarter of a quarter that ends on ``end``.

    The fiscal year is named after the calendar year in which it ends, as the
    firms name it. Quarters after the last reported fiscal year belong to the
    next fiscal year, which ends within 53 weeks.
    """
    for start, year_end in years:
        if start <= end <= year_end:
            break
    else:
        if not years:
            raise ValueError("no fiscal years reported")
        last = max(year_end for _, year_end in years)
        if not last < end <= last + dt.timedelta(weeks=53):
            raise ValueError(f"quarter ending {end} is in no reported fiscal year or the next")
        start, year_end = last + dt.timedelta(days=1), last + dt.timedelta(days=364)
    return year_end.year, round(((end - start).days + 1) / 91.3)


def quarterly_revenue(facts: dict) -> list[dict]:
    """Return a firm's quarterly revenue, with the oldest first, up to CUTOFF.

    Oracle's 10-K filings for fiscal 2018 to 2022 tag the year's revenue with
    the fourth quarter's dates. The derived fourth quarter therefore replaces
    these values (see ``quarterly_series``).
    """
    return quarterly_series(facts, REVENUE, "revenue")


def quarterly_operating_income(facts: dict) -> list[dict]:
    """Return a firm's quarterly operating income, with the oldest first, up to
    CUTOFF.

    Operating income is negative in a quarter with an operating loss.
    """
    return quarterly_series(facts, OPERATING_INCOME, "operating_income")


def quarterly_series(facts: dict, concepts: list[str], name: str) -> list[dict]:
    """Return a firm's quarterly values of ``concepts``, with the oldest first,
    up to CUTOFF.

    Each value is stored under ``name``. Firms report fourth-quarter figures
    only as part of the fiscal year. The fourth quarter is therefore the year's
    value minus the first three quarters, even where a 10-K also tags a fourth
    quarter. A reported fourth quarter that differs from the derived one by more
    than 0.5% is kept in ``q4_reported``. The series is the last SAVED_QUARTERS
    quarters of the unbroken run of quarters that ends with the last quarter
    before CUTOFF.
    """
    periods = latest_facts(facts, concepts, instant=False)
    quarters = {p: f for p, f in periods.items() if is_quarter(*p)}
    years = sorted(p for p in periods if is_year(*p))
    for year in years:
        start, end = year
        inside = sorted(q for q in quarters if start <= q[0] and q[1] < end)
        if len(inside) != 3 or inside[0][0] != start or not unbroken(inside):
            continue
        q4 = (inside[-1][1] + dt.timedelta(days=1), end)
        fact = periods[year]
        value = fact["val"] - sum(quarters[q]["val"] for q in inside)
        reported = quarters.get(q4)
        differs = reported is not None and abs(reported["val"] - value) > 0.005 * abs(value)
        quarters[q4] = {
            **fact,
            "val": value,
            "derived": True,
            "reported": reported["val"] if differs else None,
        }

    run = [q for q in sorted(quarters, key=lambda q: q[1]) if q[1] <= CUTOFF]
    for i in range(len(run) - 1, 0, -1):
        if not unbroken(run[i - 1 : i + 1]):
            run = run[i:]
            break
    run = run[-SAVED_QUARTERS:]
    rows = []
    for start, end in run:
        fact = quarters[(start, end)]
        fiscal_year, fiscal_quarter = fiscal_label(end, years)
        rows.append(
            {
                "fiscal_year": fiscal_year,
                "fiscal_quarter": fiscal_quarter,
                "start": start,
                "end": end,
                name: fact["val"] / BILLION,
                "q4_derived": fact.get("derived", False),
                "q4_reported": (
                    "" if fact.get("reported") is None else fact["reported"] / BILLION
                ),
                "concept": fact["concept"],
                "form": fact["form"],
                "filed": fact["filed"],
                "accession": fact["accn"],
            }
        )
    return rows


def unbroken(quarters: list[tuple[dt.date, dt.date]]) -> bool:
    """Return whether each quarter starts on the day after the previous quarter
    ends.
    """
    return all(
        b[0] == a[1] + dt.timedelta(days=1) for a, b in zip(quarters, quarters[1:])
    )


def balance_sheet(facts: dict) -> dict:
    """Return cash, short-term marketable securities, and total assets at the
    latest balance sheet on or before CUTOFF.
    """
    assets = latest_facts(facts, [ASSETS], instant=True)
    end = max(d for d in assets if d <= CUTOFF)
    cash = latest_facts(facts, [CASH], instant=True)[end]
    securities, concept = 0.0, ""
    for name in SECURITIES:
        found = latest_facts(facts, [name], instant=True).get(end)
        if found is not None:
            securities, concept = found["val"], name
            break
    return {
        "end": end,
        "cash_and_equivalents": cash["val"] / BILLION,
        "securities": securities / BILLION,
        "securities_concept": concept,
        "cash": (cash["val"] + securities) / BILLION,
        "total_assets": assets[end]["val"] / BILLION,
        "accession": assets[end]["accn"],
    }


def rd_latest_year(facts: dict) -> dict | None:
    """Return R&D and revenue in the latest fiscal year that ends on or before
    CUTOFF.

    Return None for a firm that does not report R&D, such as Amazon.
    """
    rd = {p: f for p, f in latest_facts(facts, RD, instant=False).items() if is_year(*p)}
    revenue = latest_facts(facts, REVENUE, instant=False)
    years = [p for p in rd if p[1] <= CUTOFF and p in revenue]
    if not years:
        return None
    year = max(years, key=lambda p: p[1])
    return {
        "fiscal_year": year[1].year,
        "start": year[0],
        "end": year[1],
        "rd": rd[year]["val"] / BILLION,
        "revenue": revenue[year]["val"] / BILLION,
        "rd_share": rd[year]["val"] / revenue[year]["val"],
        "concept": rd[year]["concept"],
    }


# Estimators (the report's eq-calib)


def gbm(x: list[float], ddof: int = 1) -> tuple[float, float]:
    """Return g and sigma of a geometric Brownian motion, from its log growth.

    ``ddof`` is the number of means estimated from ``x``.
    """
    mean = statistics.fmean(x)
    sigma = math.sqrt(sum((v - mean) ** 2 for v in x) / (len(x) - ddof))
    return mean + sigma**2 / 2, sigma


def quarterly_estimates(rows: list[dict]) -> tuple[float, float]:
    """Return g and sigma per quarter, from seasonally adjusted quarterly
    growth.

    Each fiscal quarter's mean log growth is subtracted, and the overall mean is
    added back. The adjustment therefore removes seasonality, but it does not
    remove growth. The estimate of sigma counts the four quarterly means as
    estimated, so it loses four degrees of freedom rather than one.
    """
    x = [math.log(b["revenue"] / a["revenue"]) for a, b in zip(rows, rows[1:])]
    quarter = [row["fiscal_quarter"] for row in rows[1:]]
    means = {q: statistics.fmean(v for v, p in zip(x, quarter) if p == q) for q in set(quarter)}
    overall = statistics.fmean(x)
    adjusted = [v - means[q] + overall for v, q in zip(x, quarter)]
    return gbm(adjusted, ddof=len(means))


def annual_estimates(rows: list[dict]) -> tuple[float, float]:
    """Return g and sigma per quarter, from annual log growth, ln(R_t / R_t-4).

    Annual values are converted to quarterly values as g / 4 and sigma / 2.
    """
    y = [math.log(b["revenue"] / a["revenue"]) for a, b in zip(rows, rows[4:])]
    g, sigma = gbm(y)
    return g / 4, sigma / 2


def last_years(rows: list[dict], years: int) -> list[dict] | None:
    """Return the last ``years`` years of quarters, plus the quarter before
    them.

    Return None if the series is shorter than this.
    """
    n = 4 * years + 1
    return rows[-n:] if len(rows) >= n else None


# Cost estimators


def operating_margin(rows: list[dict]) -> float:
    """Return operating income as a share of revenue, with both summed over
    ``rows``.

    Summing over four quarters removes seasonality.
    """
    return sum(r["operating_income"] for r in rows) / sum(r["revenue"] for r in rows)


def slope(x: list[float], y: list[float]) -> float:
    """Return the least-squares slope of ``y`` on ``x``, with an intercept."""
    mx, my = statistics.fmean(x), statistics.fmean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)


def costs(rows: list[dict]) -> list[float]:
    """Return operating costs, which are revenue minus operating income, for
    each row.
    """
    return [r["revenue"] - r["operating_income"] for r in rows]


def quarterly_cost_elasticity(rows: list[dict]) -> float:
    """Return the elasticity of operating costs to revenue, from seasonally
    adjusted quarterly growth.

    The elasticity is the slope of a regression of the log growth of costs on
    the log growth of revenue. Before the regression, each fiscal quarter's mean
    log growth is subtracted from both series, which removes seasonality. The
    intercept absorbs steady growth. Suppose that costs consist of variable
    costs, which are in proportion to revenue, and fixed costs, which grow
    steadily. The elasticity is then the share of costs that are variable.
    """
    revenue, cost = [r["revenue"] for r in rows], costs(rows)
    x = [math.log(b / a) for a, b in zip(revenue, revenue[1:])]
    y = [math.log(b / a) for a, b in zip(cost, cost[1:])]
    quarter = [row["fiscal_quarter"] for row in rows[1:]]

    def adjusted(values: list[float]) -> list[float]:
        means = {
            q: statistics.fmean(v for v, p in zip(values, quarter) if p == q)
            for q in set(quarter)
        }
        return [v - means[q] for v, q in zip(values, quarter)]

    return slope(adjusted(x), adjusted(y))


def annual_cost_elasticity(rows: list[dict]) -> float:
    """Return the elasticity of operating costs to revenue, from the regression
    of annual log growth ln(C_t / C_t-4) on ln(R_t / R_t-4).
    """
    revenue, cost = [r["revenue"] for r in rows], costs(rows)
    x = [math.log(b / a) for a, b in zip(revenue, revenue[4:])]
    y = [math.log(b / a) for a, b in zip(cost, cost[4:])]
    return slope(x, y)


# Damodaran tables


class TableParser(HTMLParser):
    """Collect the rows of every table in an HTML page, as lists of cell text.
    """

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.row: list[str] | None = None
        self.cell: list[str] | None = None

    def handle_starttag(self, tag, attrs) -> None:
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag) -> None:
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.rows.append(self.row)
            self.row = None

    def handle_data(self, data) -> None:
        if self.cell is not None:
            self.cell.append(data)


def number(text: str) -> int | float | str:
    """Parse a number from text, and leave other text as it is.

    For example, "$1,234.5" becomes 1234.5, "12.5%" becomes 0.125, and "52"
    becomes 52.
    """
    cleaned = text.replace("$", "").replace(",", "").strip()
    try:
        if cleaned.endswith("%"):
            return float(cleaned[:-1]) / 100
        return float(cleaned) if "." in cleaned else int(cleaned)
    except ValueError:
        return text


def damodaran_table(name: str) -> list[dict]:
    parser = TableParser()
    parser.feed((RAW / "damodaran" / f"{name}.html").read_text(encoding="utf-8"))
    header, *body = parser.rows
    width = len(header)
    return [
        {h: (r[0] if i == 0 else number(r[i])) for i, h in enumerate(header)}
        for r in body
        if len(r) == width
    ]


# Output


def cell(value):
    """Round floats to six decimals, and leave a missing value blank."""
    if isinstance(value, float):
        return "" if math.isnan(value) else round(value, 6)
    return value


def write_csv(name: str, rows: list[dict]) -> None:
    FINAL.mkdir(exist_ok=True)
    with open(FINAL / name, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: cell(v) for k, v in row.items()})
    print(f"Wrote data/params/{name} ({len(rows)} rows)")


def model_constants() -> dict[str, float]:
    """Return the numeric constants at the module level of
    source/model/economy.py.
    """
    tree = ast.parse(ECONOMY.read_text())
    return {
        node.targets[0].id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Constant)
    }


def main() -> None:
    revenue_rows, income_rows, balance_rows, rd_rows, firm_rows = [], [], [], [], []
    for name, ticker, cik in FIRMS:
        facts = load_facts(cik)
        firm = {"firm": name, "ticker": ticker, "cik": cik}
        print(name)
        series = quarterly_revenue(facts)
        revenue_rows += [{**firm, **row} for row in series]
        income = quarterly_operating_income(facts)
        income_rows += [{**firm, **row} for row in income]
        for rows, key in [(series, "revenue"), (income, "operating_income")]:
            for row in rows:
                if row["q4_reported"] != "":
                    print(
                        f"  Q4 ending {row['end']}: 10-K tags {key} {row['q4_reported']:.3f};"
                        f" year minus three quarters is {row[key]:.3f}, used"
                    )
        if ticker in EXCLUDED:
            print(f"  {len(series)} quarters of revenue; excluded from the calibration")
            continue
        sheet = balance_sheet(facts)
        balance_rows.append({**firm, **sheet})
        rd = rd_latest_year(facts)
        if rd is not None:
            rd_rows.append({**firm, **rd})
        # Operating income is matched to revenue by the end date of each quarter.
        # The start date cannot be used, because Microsoft's oldest quarter of
        # operating income starts one day later than its oldest quarter of revenue.
        income_by_end = {row["end"]: row["operating_income"] for row in income}
        both = [
            {**row, "operating_income": income_by_end[row["end"]]}
            for row in series
            if row["end"] in income_by_end
        ]
        cost_sample = last_years(both, YEARS)
        if (
            cost_sample is None
            or both[-1]["end"] != series[-1]["end"]
            or not unbroken([(row["start"], row["end"]) for row in cost_sample])
        ):
            raise ValueError(f"{name}: operating income is missing quarters of the sample")

        recent = series[-LEVEL_QUARTERS:]
        revenue = statistics.fmean(row["revenue"] for row in recent)
        sample = last_years(series, YEARS)
        g, sigma = quarterly_estimates(sample)
        g_annual, sigma_annual = annual_estimates(sample)
        row = {
            **firm,
            "first_quarter_end": recent[0]["end"],
            "last_quarter_end": recent[-1]["end"],
            "revenue": revenue,
            "g": g,
            "sigma": sigma,
            "annual_growth": math.exp(4 * g) - 1,
            "g_annual_method": g_annual,
            "sigma_annual_method": sigma_annual,
        }
        for years in CHECK_YEARS:
            longer = last_years(series, years)
            g_y, s_y = quarterly_estimates(longer) if longer else (math.nan, math.nan)
            ga_y, sa_y = annual_estimates(longer) if longer else (math.nan, math.nan)
            row |= {
                f"g_{years}y": g_y,
                f"sigma_{years}y": s_y,
                f"g_annual_method_{years}y": ga_y,
                f"sigma_annual_method_{years}y": sa_y,
            }
        row |= {
            "balance_sheet_date": sheet["end"],
            "cash": sheet["cash"],
            "cash_to_revenue": sheet["cash"] / revenue,
            "cash_to_assets": sheet["cash"] / sheet["total_assets"],
            "rd_share": rd["rd_share"] if rd else math.nan,
            "operating_margin": operating_margin(both[-LEVEL_QUARTERS:]),
            "cost_elasticity": quarterly_cost_elasticity(cost_sample),
            "cost_elasticity_annual_method": annual_cost_elasticity(cost_sample),
        }
        firm_rows.append(row)
    firm_rows.sort(key=lambda row: -row["revenue"])

    write_csv("sec_revenue_quarterly.csv", revenue_rows)
    write_csv("sec_operating_income_quarterly.csv", income_rows)
    write_csv("sec_balance_sheet.csv", balance_rows)
    write_csv("sec_rd_annual.csv", rd_rows)
    tables = {}
    for name in DAMODARAN:
        tables[name] = damodaran_table(name)
        write_csv(f"damodaran_{name.replace('&', '').lower()}.csv", tables[name])
    write_csv("calibration_firms.csv", firm_rows)

    def median(key: str) -> float:
        return statistics.median(r[key] for r in firm_rows if not math.isnan(r[key]))

    log_revenue = [math.log(r["revenue"]) for r in firm_rows]
    # Costs per unit of revenue at the start are 1 - margin. These costs are split
    # into variable and fixed costs. The variable share is the elasticity of costs
    # to revenue.
    cost_per_revenue = 1 - median("operating_margin")
    elasticity = median("cost_elasticity")
    elasticity_annual = median("cost_elasticity_annual_method")
    constants = model_constants()
    summary = [
        ("MEAN_REVENUE", statistics.fmean(r["revenue"] for r in firm_rows),
         "mean revenue over the last four quarters"),
        ("REVENUE_SPREAD", statistics.stdev(log_revenue),
         "standard deviation of log revenue"),
        ("REVENUE_MULTIPLE", 4 * damodaran_row(tables, "psdata", "Semiconductor", "EV/Sales"),
         "4 x EV/Sales, semiconductors"),
        ("REVENUE_MULTIPLE", 4 * damodaran_row(tables, "psdata", "Software (System & Application)", "EV/Sales"),
         "4 x EV/Sales, system and application software"),
        ("GROWTH", median("g"), "median g, seasonally adjusted quarterly growth, 5 years"),
        ("GROWTH", median("g_annual_method"), "median g, annual growth, 5 years"),
        ("VOLATILITY", median("sigma"), "median sigma, seasonally adjusted quarterly growth, 5 years"),
        ("VOLATILITY", median("sigma_annual_method"), "median sigma, annual growth, 5 years"),
        ("START_CASH", statistics.fmean(r["cash"] for r in firm_rows),
         "mean cash and short-term marketable securities"),
        ("COST_SHARE", elasticity * cost_per_revenue,
         "median cost elasticity x (1 - median operating margin), seasonally adjusted quarterly growth, 5 years"),
        ("COST_SHARE", elasticity_annual * cost_per_revenue,
         "median cost elasticity x (1 - median operating margin), annual growth, 5 years"),
        ("FIXED_COST_SHARE", (1 - elasticity) * cost_per_revenue,
         "(1 - median cost elasticity) x (1 - median operating margin), seasonally adjusted quarterly growth, 5 years"),
        ("FIXED_COST_SHARE", (1 - elasticity_annual) * cost_per_revenue,
         "(1 - median cost elasticity) x (1 - median operating margin), annual growth, 5 years"),
    ]
    calibration = [
        {"constant": c, "model": constants.get(c), "data": v, "basis": basis}
        for c, v, basis in summary
    ]
    for key, basis in [
        ("cash_to_revenue", "median cash / quarterly revenue"),
        ("cash_to_assets", "median cash / total assets"),
        ("rd_share", "median R&D / revenue, latest fiscal year"),
        ("operating_margin", "median operating margin, last four quarters"),
        ("cost_elasticity", "median cost elasticity, seasonally adjusted quarterly growth, 5 years"),
        ("cost_elasticity_annual_method", "median cost elasticity, annual growth, 5 years"),
    ]:
        calibration.append({"constant": "", "model": None, "data": median(key), "basis": basis})
    for dataset, column in [
        ("psdata", "EV/Sales"),
        ("wacc", "Cost of Capital"),
        ("histgr", "Expected Growth in Revenues - Next 5 years"),
        ("cash", "Cash/Total Assets"),
        ("cash", "Cash/Revenues"),
        ("R&D", "Current R&D as % of Revenue"),
    ]:
        for industry in INDUSTRIES:
            calibration.append({
                "constant": "",
                "model": None,
                "data": damodaran_row(tables, dataset, industry, column),
                "basis": f"Damodaran {dataset}: {column}, {industry}",
            })
    write_csv("calibration.csv", calibration)
    print()
    for row in calibration:
        model = "" if row["model"] is None else f"model {row['model']:<6} "
        print(f"{row['constant']:<17}{model:<13}data {row['data']:8.4f}  {row['basis']}")


def damodaran_row(tables: dict, dataset: str, industry: str, column: str) -> float:
    (row,) = [r for r in tables[dataset] if next(iter(r.values())) == industry]
    return row[column]


if __name__ == "__main__":
    main()
