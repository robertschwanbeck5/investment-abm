"""Compare runs across k, the share of spending that buys the investor's products.

Run it with ``python experiment.py``. For each way of valuing commitments,
each k and each seed, it runs the model through the investment phase and the
shock. Every run commits the same spending per unit invested (the model's
``spend``), so k changes only who is paid. Then it:

- prints the mean outcome for each valuation and k,
- saves one row per run to ``results/runs.csv``,
- saves one row per firm per run to ``results/firms.csv``,
- saves a chart to ``results/outcomes_by_k.png``.

k = 0 is the baseline: the same spending, none of it circular. Runs with the
same seed make the same investment choices and shock the same firms at every
k and valuation, so they differ only in the amounts and values that follow.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from model import VALUATIONS, Economy
from style import BLUE, ORANGE, TEXT

K_VALUES = (0.0, 0.25, 0.5, 0.75, 1.0)
SEEDS = range(200)  # failures are rare events; 20 seeds overstated the k effect about 2x
RESULTS = Path(__file__).parent / "results"
COLORS = dict(zip(VALUATIONS, (BLUE, ORANGE), strict=True))  # color follows the valuation


def run_once(k: float, valuation: str, seed: int) -> tuple[dict, pd.DataFrame]:
    """Run one model. Return its outcomes, and one row of outcomes per firm.

    Growth, inflation, circular share and concentration are measured at the
    end of the investment phase. Failures and value lost are measured after
    the shock.
    """
    model = Economy(k=k, commitment_valuation=valuation, seed=seed)
    model.run_model()
    data = model.datacollector.get_model_vars_dataframe()
    start, before, after = data.iloc[0], data.iloc[-2], data.iloc[-1]
    run = {
        "valuation": valuation,
        "k": k,
        "seed": seed,
        "firms": len(model.firms),
        "book_growth": before.book_value / start.book_value,
        "market_growth": before.market_value / start.market_value,
        "inflation": before.inflation,
        "circular_share": before.circular_share,
        "concentration": before.concentration,
        "effective_firms": 1.0 / before.concentration,
        "failures": after.failures,
        "contagion_failures": after.contagion_failures,
        "waves": after.waves,
        "value_lost": 1.0 - after.market_value / before.market_value,
    }
    agents = model.datacollector.get_agent_vars_dataframe()
    first, last, end = (
        agents.xs(step, level="Step") for step in (0, model.invest_steps, model.steps)
    )
    firms = pd.DataFrame(
        {
            "valuation": valuation,
            "k": k,
            "seed": seed,
            "growth": last.book_value / first.book_value,
            "circular_share": last.circular_share,
            "shocked": end.shocked,
            "failed": end.failed,
        }
    )
    return run, firms


def draw(ax: Axes, runs: pd.DataFrame, column: str, scale: float = 1.0) -> None:
    """Plot the mean of ``column`` by k, one line per valuation.

    Bands shade the middle half of runs.
    """
    for valuation, color in COLORS.items():
        by_k = runs[runs.valuation == valuation].groupby("k")[column]
        mean = by_k.mean() * scale
        ax.fill_between(
            mean.index,
            by_k.quantile(0.25) * scale,
            by_k.quantile(0.75) * scale,
            color=color,
            alpha=0.15,
            lw=0,
        )
        ax.plot(
            mean.index,
            mean,
            color=color,
            marker="o",
            markersize=5,
            label=f"{valuation.capitalize()} valuation",
        )


def plot(runs: pd.DataFrame) -> Figure:
    """Draw six outcomes against k, one line per way of valuing commitments."""
    fig = Figure(figsize=(10, 6.4))
    axes = fig.subplots(2, 3, sharex=True)
    (growth, circular, spread), (failures, contagion, lost) = axes
    fig.suptitle(
        f"Outcomes by k ({runs.seed.nunique()} seeds; line: mean, "
        "band: middle half of runs)",
        x=0.02,
        ha="left",
        fontsize=11,
    )

    draw(growth, runs, "market_growth")
    growth.set_title("Growth in market value, investment phase (×)")

    draw(circular, runs, "circular_share")
    circular.set_title("Circular share of own value")

    draw(spread, runs, "effective_firms")
    spread.set(
        title="Effective number of firms (1 ÷ Herfindahl)",
        ylim=(0, runs.firms.max()),
    )

    draw(failures, runs, "failures")
    failures.set(title="Failed firms after the shock", ylim=(0, None))

    draw(contagion, runs, "contagion_failures")
    contagion.set(title="Failed firms the shock did not hit", ylim=(0, None))

    draw(lost, runs, "value_lost", scale=100)
    lost.set(title="Market value lost in the shock (%)", ylim=(0, None))

    for ax in axes[1]:
        ax.set_xticks(K_VALUES)
    fig.supxlabel(
        "k: share of the investee's spending that buys the investor's products",
        fontsize=9,
        color=TEXT,
    )
    handles, labels = growth.get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper right", ncol=2)
    return fig


def main() -> None:
    """Run every valuation, k and seed, print the means and save the results."""
    results = [
        run_once(k, valuation, seed)
        for valuation in VALUATIONS
        for k in K_VALUES
        for seed in SEEDS
    ]
    runs = pd.DataFrame([run for run, _ in results])
    firms = pd.concat([firms for _, firms in results]).reset_index()

    RESULTS.mkdir(exist_ok=True)
    runs.to_csv(RESULTS / "runs.csv", index=False)
    firms.to_csv(RESULTS / "firms.csv", index=False)
    plot(runs).savefig(RESULTS / "outcomes_by_k.png", dpi=150)

    means = runs.drop(columns=["seed", "firms"]).groupby(["valuation", "k"], sort=False)
    print(means.mean().round(3).T.to_string())
    print(f"\nSaved runs.csv, firms.csv and outcomes_by_k.png to {RESULTS}/")


if __name__ == "__main__":
    main()
