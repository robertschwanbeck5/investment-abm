"""Interactive dashboard for the economy, built on Mesa's SolaraViz.

Run it with ``solara run app.py``. Page 0 shows a run as it goes: its phase,
the network of stakes and purchase commitments, each firm's value by source
and economy-wide measures over time. Page 1 lists the firms in a table.
"""

from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd
import solara
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from mesa.visualization import Slider, SolaraViz
from mesa.visualization.utils import update_counter

from model import Economy
from style import BLUE, GREEN, MUTED, ORANGE, RED, TEXT, VIOLET


def firm_table(model: Economy) -> pd.DataFrame:
    """Return one row per firm with its values and the sources of its book value.

    Book value is cash, plus the value of asset holdings, plus what other
    firms still owe it, minus what it still owes them, plus stakes in other
    firms, minus losses from failures.
    """
    valuation = model.valuation
    stakes = model.cross_holdings() @ valuation.book
    return pd.DataFrame(
        {
            "Book": valuation.book,
            "Market": valuation.market,
            "Cash": [firm.cash for firm in model.firms],
            "Asset value": [firm.asset_value for firm in model.firms],
            "Owed to firm": [firm.owed_to for firm in model.firms],
            "Owed by firm": [firm.owed_by for firm in model.firms],
            "Stakes in firms": stakes,
            # Clipped at 0 to drop rounding noise when no firm has failed.
            "Failure losses": np.clip(model.own_values + stakes - valuation.book, 0, None),
            "Shocked": [firm.shocked for firm in model.firms],
            "Failed": valuation.failed,
        },
        index=[f"F{firm.index}" for firm in model.firms],
    )


@solara.component
def RunStatus(model: Economy) -> None:
    """Say which phase the run is in, and what the shock did."""
    update_counter.get()
    if model.steps <= model.invest_steps:
        text = (
            f"**Investment phase**, step {model.steps} of {model.total_steps}, "
            f"with k = {model.k:g}. The shock hits at step {model.invest_steps + 1}."
        )
    else:
        hit = ", ".join(f"F{firm.index}" for firm in model.firms if firm.shocked)
        failed = int(model.valuation.failed.sum())
        contagion = sum(firm.failed and not firm.shocked for firm in model.firms)
        outcome = (
            f"{failed} of {len(model.firms)} firms failed, {contagion} of them "
            f"not hit by the shock, in {model.waves} waves"
            if failed
            else "No firm failed"
        )
        end = "The run is over." if not model.running else f"Step {model.steps} of {model.total_steps}."
        text = f"**Shock** at step {model.invest_steps + 1} hit {hit}. {outcome}. {end}"
    with solara.Card("Run", margin=0):
        solara.Markdown(text)


@solara.component
def Network(model: Economy) -> None:
    """Draw firms on a ring, with their stakes and purchase commitments.

    A stake points from the investor to the firm it holds. A purchase
    commitment points from the buyer to the seller, so a circular deal shows
    as a loop between two firms.
    """
    update_counter.get()
    firms = list(model.firms)
    book = model.valuation.book
    pos = nx.circular_layout(firms)
    sizes = np.clip(300 * book / book.mean(), 60, 1200)
    held = model.cross_holdings()
    stakes = list(model.ownership.edges)
    # One line per buyer -> seller pair, however many deals it has.
    purchases = model.purchases()
    buys = [(firms[j], firms[i]) for i, j in zip(*purchases.nonzero())]
    per_step = purchases[purchases > 0]
    # Arrowheads stop at the edge of each node, so they need every node's size.
    common = {
        "nodelist": firms,
        "node_size": sizes,
        "arrowsize": 8,
        "connectionstyle": "arc3,rad=0.15",
    }

    fig = Figure()
    ax = fig.subplots()
    ax.set_axis_off()
    ax.set_aspect("equal")
    ax.set_title("Stakes and purchase commitments")
    nx.draw_networkx_edges(
        model.ownership,
        pos,
        edgelist=stakes,
        width=[0.4 + 8 * held[u.index, v.index] for u, v in stakes],
        edge_color=VIOLET,
        ax=ax,
        **common,
    )
    nx.draw_networkx_edges(
        model.ownership,
        pos,
        edgelist=buys,
        width=list(0.5 + 2.5 * per_step / per_step.max()) if buys else 1.0,
        edge_color=GREEN,
        style="dashed",
        ax=ax,
        **common,
    )
    nx.draw_networkx_nodes(
        model.ownership,
        pos,
        nodelist=firms,
        node_size=sizes,
        node_color=[RED if firm.failed else BLUE for firm in firms],
        edgecolors=[TEXT if firm.shocked else "white" for firm in firms],
        linewidths=[2.5 if firm.shocked else 1.0 for firm in firms],
        ax=ax,
    )
    nx.draw_networkx_labels(
        model.ownership,
        pos,
        labels={firm: str(firm.index) for firm in firms},
        font_size=7,
        font_color="white",
        ax=ax,
    )
    ax.legend(
        handles=[
            Line2D([], [], marker="o", ls="", color=BLUE, label="Firm"),
            Line2D([], [], marker="o", ls="", color=RED, label="Failed"),
            Line2D(
                [], [], marker="o", ls="", mfc="white", mec=TEXT, mew=2, label="Shocked"
            ),
            Line2D([], [], color=VIOLET, label="Stake"),
            Line2D([], [], color=GREEN, ls="--", label="Purchase commitment"),
        ],
        loc="upper center",
        bbox_to_anchor=(0.5, 0.0),
        ncol=5,
    )
    ax.text(
        0.0,
        0.0,
        "Area: book value. Line width: share held, or purchases per step.",
        transform=ax.transAxes,
        fontsize=7,
        color=MUTED,
    )
    solara.FigureMatplotlib(fig)


@solara.component
def FirmValues(model: Economy) -> None:
    """Draw each firm's book value as stacked sources, with debts and losses below 0."""
    update_counter.get()
    table = firm_table(model)
    sources = table[
        ["Cash", "Asset value", "Owed to firm", "Stakes in firms"]
    ].assign(
        **{
            "Owed by firm": -table["Owed by firm"],
            "Failure losses": -table["Failure losses"],
        }
    )

    fig = Figure()
    ax = fig.subplots()
    # Pandas stacks negative values below zero, separately from positive ones.
    sources.plot.bar(
        stacked=True,
        ax=ax,
        color=[BLUE, ORANGE, GREEN, VIOLET, MUTED, RED],
        width=0.7,
        edgecolor="white",
        linewidth=1,
        rot=0,
    )
    ax.set_title("Firm book value by source")
    ax.set_ylabel("Value")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=3)
    solara.FigureMatplotlib(fig)


@solara.component
def EconomyOverTime(model: Economy) -> None:
    """Draw the collected economy-wide data as six small charts."""
    update_counter.get()
    data = model.datacollector.get_model_vars_dataframe()

    fig = Figure(figsize=(6.4, 7.0))
    (values, circular), (concentration, failures), (integration, diversification) = fig.subplots(
        3, 2, sharex=True
    )
    fig.suptitle("Economy over time", x=0.02, ha="left", fontsize=11)

    values.plot(data["book_value"], color=BLUE, label="Book")
    values.plot(data["market_value"], color=ORANGE, label="Market")
    values.set_title("Total firm value")
    values.legend(loc="upper left")

    circular.plot(data["circular_share"], color=GREEN)
    circular.set_title("Still owed under commitments, share of own value")

    concentration.plot(data["concentration"], color=BLUE)
    concentration.set_title("Concentration (Herfindahl)")

    failures.step(data.index, data["failures"], where="post", color=RED, label="All")
    failures.step(
        data.index,
        data["contagion_failures"],
        where="post",
        color=ORANGE,
        label="Not shocked",
    )
    failures.set(title="Failed firms", ylim=(0, len(model.firms)))
    failures.yaxis.set_major_locator(MaxNLocator(integer=True))
    failures.legend(loc="upper left")

    integration.plot(data["integration"], color=VIOLET)
    integration.set(title="Integration: share held by other firms", ylim=(0, 1))

    diversification.plot(data["diversification"], color=VIOLET)
    diversification.set_title("Diversification: holders per firm")

    # The x axis is shared; whole steps only, and a usable range at step 0.
    values.set_xlim(0, max(len(data) - 1, 1))
    values.xaxis.set_major_locator(MaxNLocator(integer=True))
    for ax in (integration, diversification):
        ax.set_xlabel("Step")
    solara.FigureMatplotlib(fig)


@solara.component
def FirmTable(model: Economy) -> None:
    """Show the firm table."""
    update_counter.get()
    with solara.Card("Firms", margin=0):
        solara.DataFrame(
            firm_table(model).round(1),
            items_per_page=len(model.firms),
            scrollable=True,
        )


model_params = {
    "seed": {"type": "InputText", "value": 42, "label": "Random seed"},
    "k": Slider("k: share of investment spent back", 0.5, 0.0, 1.0, 0.05),
    "num_firms": Slider("Firms", 10, 2, 30, 1),
    "invest_steps": Slider("Investment steps before the shock", 50, 10, 200, 10),
    "total_steps": Slider("Total steps", 100, 20, 300, 10),
    "invest_prob": Slider("Chance to invest per step", 0.2, 0.0, 1.0, 0.05),
    "invest_share": Slider("Share of cash invested", 0.1, 0.05, 0.5, 0.05),
    "invest_by_value": {
        "type": "Checkbox",
        "value": True,
        "label": "Invest in proportion to value (off: at random)",
    },
    "shock_size": Slider("Revenue lost in the shock", 0.8, 0.0, 1.0, 0.05),
    "shock_share": Slider("Share of assets shocked", 0.3, 0.0, 1.0, 0.1),
    "threshold": Slider("Failure threshold", 0.9, 0.5, 1.0, 0.01),
}

page = SolaraViz(
    Economy(seed=42, threshold=model_params["threshold"].value),
    components=[
        (RunStatus, 0),
        (Network, 0),
        (FirmValues, 0),
        (EconomyOverTime, 0),
        (FirmTable, 1),
    ],
    model_params=model_params,
    name="Circular investment ABM",
)
page  # noqa: B018
