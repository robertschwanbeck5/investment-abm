"""Compare runs across values of k, the share of each investment spent back.

Run it with ``python experiment.py``. For every k and seed, it runs the model
through the investment phase and the shock. Then it:

- prints the mean outcome for each k,
- saves one row per run to ``results/runs.csv``,
- saves one row per firm per run to ``results/firms.csv``,
- saves a chart to ``results/outcomes_by_k.png``.

k = 0 is the baseline: investment without purchase-back commitments.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from firms import Firm
from model import Economy
from style import BLUE, GREEN, ORANGE, RED

K_VALUES = (0.0, 0.25, 0.5, 0.75, 1.0)
SEEDS = range(20)
RESULTS = Path(__file__).parent / "results"


def run_once(k: float, seed: int) -> tuple[dict, pd.DataFrame]:
    """Run one model. Return its outcomes, and one row of outcomes per firm.

    Growth, inflation, circular share, concentration, integration and
    diversification are measured at the end of the investment phase. Failures and value lost are measured after
    the shock.
    """
    model = Economy(k=k, seed=seed)
    model.run_model()
    data = model.datacollector.get_model_vars_dataframe()
    start, before, after = data.iloc[0], data.iloc[-2], data.iloc[-1]
    run = {
        "k": k,
        "seed": seed,
        "book_growth": before.book_value / start.book_value,
        "market_growth": before.market_value / start.market_value,
        "inflation": before.inflation,
        "circular_share": before.circular_share,
        "concentration": before.concentration,
        "integration": before.integration,
        "diversification": before.diversification,
        "failures": after.failures,
        "contagion_failures": after.contagion_failures,
        "waves": after.waves,
        "value_lost": 1.0 - after.market_value / before.market_value,
    }
    agents = model.datacollector.get_agenttype_vars_dataframe(Firm)
    first, last, end = (
        agents.xs(step, level="Step") for step in (0, model.invest_steps, model.steps)
    )
    firms = pd.DataFrame(
        {
            "k": k,
            "seed": seed,
            "growth": last.book_value / first.book_value,
            "circular_share": last.circular_share,
            "shocked": end.shocked,
            "failed": end.failed,
        }
    )
    return run, firms


def draw(ax: Axes, runs: pd.DataFrame, column: str, color: str, label: str) -> None:
    """Plot the mean of ``column`` for each k, shading the middle half of runs."""
    by_k = runs.groupby("k")[column]
    mean = by_k.mean()
    ax.fill_between(
        mean.index, by_k.quantile(0.25), by_k.quantile(0.75), color=color, alpha=0.15, lw=0
    )
    ax.plot(mean.index, mean, color=color, marker="o", markersize=5, label=label)


def plot(runs: pd.DataFrame) -> Figure:
    """Draw four outcomes against k: lines are means, bands the middle half of runs."""
    fig = Figure(figsize=(8, 6))
    (growth, circular), (concentration, failures) = fig.subplots(2, 2, sharex=True)
    fig.suptitle(
        f"Outcomes by k ({runs.seed.nunique()} seeds; line: mean, band: middle half of runs)",
        x=0.02,
        ha="left",
        fontsize=11,
    )

    draw(growth, runs, "book_growth", BLUE, "Book")
    draw(growth, runs, "market_growth", ORANGE, "Market")
    growth.set_title("Growth in total value, investment phase (×)")
    growth.legend(loc="upper right")

    draw(circular, runs, "circular_share", GREEN, "Circular share")
    circular.set_title("Still owed under purchase commitments, share of own value")

    draw(concentration, runs, "concentration", BLUE, "Concentration")
    concentration.set_title("Concentration of book value (Herfindahl)")

    draw(failures, runs, "failures", RED, "All")
    draw(failures, runs, "contagion_failures", ORANGE, "Not hit by the shock")
    failures.set_title("Failed firms after the shock")
    failures.legend(loc="upper left")

    for ax in (concentration, failures):
        ax.set_xlabel("k")
        ax.set_xticks(K_VALUES)
    return fig


def main() -> None:
    """Run every k and seed, print the means and save the results."""
    results = [run_once(k, seed) for k in K_VALUES for seed in SEEDS]
    runs = pd.DataFrame([run for run, _ in results])
    firms = pd.concat([firms for _, firms in results]).reset_index()

    RESULTS.mkdir(exist_ok=True)
    runs.to_csv(RESULTS / "runs.csv", index=False)
    firms.to_csv(RESULTS / "firms.csv", index=False)
    plot(runs).savefig(RESULTS / "outcomes_by_k.png", dpi=150)

    print(runs.drop(columns="seed").groupby("k").mean().round(3).T.to_string())
    print(f"\nSaved runs.csv, firms.csv and outcomes_by_k.png to {RESULTS}/")


if __name__ == "__main__":
    main()
