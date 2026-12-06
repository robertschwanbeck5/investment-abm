"""Interactive dashboard for the economy, built on Mesa's SolaraViz.

Run it with ``solara run app.py``, or run this file directly (``python
app.py``, or VS Code's Run button), which starts the same server. Page 0 shows
a run as it goes: its phase, the network of stakes and purchase commitments,
each firm's value by source and economy-wide measures over time. Page 1 lists
the firms in a table.
"""

from __future__ import annotations

import sys

import networkx as nx
import numpy as np
import pandas as pd
import solara
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from mesa.visualization import Slider, SolaraViz
from mesa.visualization.utils import update_counter

from model import MULTIPLE, VALUATIONS, Economy
from style import BLUE, GREEN, MAGENTA, MUTED, ORANGE, RED, TEXT, VIOLET

# Color follows each source of value, whichever sources a chart shows.
SOURCE_COLORS = {
    "Cash": BLUE,
    "End-user revenue value": ORANGE,
    "Circular revenue value": GREEN,
    "Stakes in firms": VIOLET,
    "Commitments owed": MAGENTA,
    "Failure losses": RED,
}


def firm_table(model: Economy) -> pd.DataFrame:
    """Return one row per firm with its values and the sources of its book value.

    Book value is cash, plus the value of end-user revenue and of purchases
    other firms owe, plus stakes in other firms, minus purchases the firm owes
    (booked only under contracted valuation) and losses from failures.
    """
    valuation = model.valuation
    stakes = model.cross_holdings() @ valuation.book
    return pd.DataFrame(
        {
            "Book": valuation.book,
            "Market": valuation.market,
            "Cash": [firm.cash for firm in model.firms],
            "End-user revenue value": [
                MULTIPLE * firm.end_user_revenue for firm in model.firms
            ],
            "Circular revenue value": model.circular_values,
            "Stakes in firms": stakes,
            "Commitments owed": model.commitments_owed,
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
    if model.running:
        text = (
            f"**Investment phase**, step {model.steps} of {model.invest_steps}, "
            f"with k = {model.k:g}, spend = {model.spend:g} and "
            f"{model.commitment_valuation} valuation of commitments. "
            f"The shock hits at step {model.invest_steps + 1}."
        )
    else:
        hit = ", ".join(f"F{firm.index}" for firm in model.firms if firm.shocked)
        failed = int(model.valuation.failed.sum())
        contagion = sum(firm.failed and not firm.shocked for firm in model.firms)
        outcome = (
            f"{failed} of {len(model.firms)} firms failed, {contagion} of them "
            f"not hit by the shock, in {model.valuation.waves} waves"
            if failed
            else "No firm failed"
        )
        text = (
            f"**Shock** at step {model.invest_steps + 1} hit {hit}. {outcome}. "
            "The run is over."
        )
    with solara.Card("Run", margin=0):
        solara.Markdown(text)


@solara.component
def Network(model: Economy) -> None:
    """Draw firms on a ring, with their stakes and purchase commitments.

    A stake points from the investor to the firm it holds. A purchase
    commitment points from the buyer to the seller, so a circular deal shows
    as a loop between two firms. Purchases from outside suppliers are not
    drawn.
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
    """Draw each firm's book value as stacked sources, with deductions below 0."""
    update_counter.get()
    table = firm_table(model)
    deductions = ["Commitments owed", "Failure losses"]
    sources = table[list(SOURCE_COLORS)].assign(
        **{name: -table[name] for name in deductions}
    )
    if model.commitment_valuation == "recurring":
        # Nothing is booked as owed, so leave the empty series out of the legend.
        sources = sources.drop(columns="Commitments owed")

    fig = Figure()
    ax = fig.subplots()
    # Pandas stacks negative values below zero, separately from positive ones.
    sources.plot.bar(
        stacked=True,
        ax=ax,
        color=[SOURCE_COLORS[name] for name in sources.columns],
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
    """Draw the collected economy-wide data as four small charts."""
    update_counter.get()
    data = model.datacollector.get_model_vars_dataframe()

    fig = Figure()
    (values, circular), (concentration, failures) = fig.subplots(2, 2, sharex=True)
    fig.suptitle("Economy over time", x=0.02, ha="left", fontsize=11)

    values.plot(data["book_value"], color=BLUE, label="Book")
    values.plot(data["market_value"], color=ORANGE, label="Market")
    values.set_title("Total firm value")
    values.legend(loc="upper left")

    circular.plot(data["circular_share"], color=GREEN)
    circular.set_title("Circular share of own value")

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

    # The x axis is shared; whole steps only, and a usable range at step 0.
    values.set_xlim(0, max(len(data) - 1, 1))
    values.xaxis.set_major_locator(MaxNLocator(integer=True))
    for ax in (concentration, failures):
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
    "k": Slider("k: share of spending bought from the investor", 0.5, 0.0, 1.0, 0.05),
    "spend": Slider("Spending per unit invested", 1.0, 0.0, 1.0, 0.05),
    "commitment_valuation": {
        "type": "Select",
        "value": "recurring",
        "values": list(VALUATIONS),
        "label": "Value commitments as",
    },
    "num_firms": Slider("Firms", 10, 2, 30, 1),
    "invest_steps": Slider("Investment steps", 50, 10, 200, 10),
    "invest_prob": Slider("Chance to invest per step", 0.2, 0.0, 1.0, 0.05),
    "invest_share": Slider("Share of cash invested", 0.1, 0.05, 0.5, 0.05),
    "shock_size": Slider("Revenue lost in the shock", 0.8, 0.0, 1.0, 0.05),
    "shock_share": Slider("Share of firms shocked", 0.3, 0.0, 1.0, 0.1),
    "threshold": Slider("Failure threshold", 0.8, 0.5, 1.0, 0.01),
    "failure_cost": Slider("Failure cost", 0.3, 0.0, 1.0, 0.05),
}

page = SolaraViz(
    Economy(seed=42),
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

# Run directly rather than by the Solara server (which also runs this file as
# __main__, but only after loading solara.server.app): start the server here.
if __name__ == "__main__" and "solara.server.app" not in sys.modules:
    from solara.__main__ import cli

    cli(["run", __file__])
