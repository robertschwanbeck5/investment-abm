"""Interactive dashboard for the economy, built on Mesa's SolaraViz.

Run it with ``solara run app.py``. Page 0 shows the model as it runs: the
ownership network, each firm's book value by source, economy-wide measures
over time, and a panel for revenue shocks. Page 1 lists the firms in a table.
"""

from __future__ import annotations

import matplotlib as mpl
import networkx as nx
import numpy as np
import pandas as pd
import solara
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from mesa.visualization import Slider, SolaraViz
from mesa.visualization.utils import force_update, update_counter

from agents import Asset
from model import Economy

# Series colors in a fixed order, plus a red reserved for failures.
BLUE, ORANGE, GREEN, RED = "#2a78d6", "#eb6834", "#1baf7a", "#d03b3b"
TEXT, MUTED = "#52514e", "#898781"

# One chart style for every figure: light gridlines, no top or right spines,
# left-aligned titles and no legend frames.
mpl.rcParams.update(
    {
        "figure.figsize": (6.4, 4.8),
        "figure.constrained_layout.use": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#c3c2b7",
        "axes.grid": True,
        "axes.grid.axis": "y",
        "axes.axisbelow": True,
        "axes.titlelocation": "left",
        "axes.titlesize": 10,
        "axes.labelcolor": TEXT,
        "grid.color": "#e1e0d9",
        "grid.linewidth": 0.5,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.labelcolor": TEXT,
        "ytick.labelcolor": TEXT,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.frameon": False,
        "legend.fontsize": 7,
        "lines.linewidth": 1.5,
    }
)


def firm_table(model: Economy) -> pd.DataFrame:
    """Return one row per firm with its values and the sources of its book value.

    Book value is cash plus asset stakes plus stakes in other firms, minus any
    failure cost.
    """
    valuation, graph = model.valuation, model.graph
    asset_values = np.array([asset.value for asset in model.assets])
    failure_cost = (
        0.0 if model.failure_costs is None else model.failure_costs * valuation.failed
    )
    return pd.DataFrame(
        {
            "Book": valuation.book,
            "Market": valuation.market,
            "Price": valuation.price,
            "Cash": [firm.cash for firm in model.firms],
            "Asset stakes": graph.asset_holdings() @ asset_values,
            "Stakes in firms": graph.cross_holdings() @ valuation.book,
            "Failure cost": failure_cost,
            "Held by firms %": 100 * graph.cross_holdings().sum(axis=0),
            "Failed": valuation.failed,
        },
        index=[f"F{i}" for i in range(len(model.firms))],
    )


@solara.component
def OwnershipNetwork(model: Economy) -> None:
    """Draw firms on an inner ring and assets on an outer ring, linked by holdings.

    Node area shows value, and line width shows the share of the issuer held.
    Nodes keep their positions from step to step.
    """
    update_counter.get()
    graph, valuation = model.graph, model.valuation
    firms, assets = list(model.firms), list(model.assets)
    pos = nx.shell_layout(graph.g, nlist=[firms, assets])
    firm_sizes = np.clip(300 * valuation.book / valuation.book.mean(), 60, 1200)
    # An asset at its starting value of 1,000 gets area 160.
    asset_sizes = np.clip([0.16 * asset.value for asset in assets], 15, 600)
    asset_edges = [(u, v) for u, v in graph.g.edges if isinstance(v, Asset)]
    firm_edges = [(u, v) for u, v in graph.g.edges if not isinstance(v, Asset)]

    def widths(edges: list) -> list[float]:
        return [0.4 + 8 * graph.shares(u, v) / v.total_shares for u, v in edges]

    fig = Figure()
    ax = fig.subplots()
    ax.set_axis_off()
    ax.set_aspect("equal")
    ax.set_title("Ownership network")
    nx.draw_networkx_edges(
        graph.g,
        pos,
        edgelist=asset_edges,
        width=widths(asset_edges),
        edge_color=ORANGE,
        alpha=0.35,
        arrows=False,
        ax=ax,
    )
    # Arrowheads stop at the edge of each node, so they need every node's size.
    nx.draw_networkx_edges(
        graph.g,
        pos,
        edgelist=firm_edges,
        width=widths(firm_edges),
        edge_color=GREEN,
        arrows=True,
        arrowsize=8,
        connectionstyle="arc3,rad=0.2",
        nodelist=[*firms, *assets],
        node_size=[*firm_sizes, *asset_sizes],
        ax=ax,
    )
    nx.draw_networkx_nodes(
        graph.g,
        pos,
        nodelist=assets,
        node_shape="s",
        node_size=asset_sizes,
        node_color=ORANGE,
        edgecolors="white",
        ax=ax,
    )
    nx.draw_networkx_nodes(
        graph.g,
        pos,
        nodelist=firms,
        node_size=firm_sizes,
        node_color=[RED if failed else BLUE for failed in valuation.failed],
        edgecolors="white",
        ax=ax,
    )
    nx.draw_networkx_labels(
        graph.g,
        pos,
        labels={firm: str(i) for i, firm in enumerate(firms)},
        font_size=7,
        font_color="white",
        ax=ax,
    )
    nx.draw_networkx_labels(
        graph.g,
        {asset: pos[asset] * 1.12 for asset in assets},
        labels={asset: f"A{i}" for i, asset in enumerate(assets)},
        font_size=7,
        font_color=TEXT,
        ax=ax,
    )
    ax.legend(
        handles=[
            Line2D([], [], marker="o", ls="", color=BLUE, label="Firm"),
            Line2D([], [], marker="o", ls="", color=RED, label="Failed firm"),
            Line2D([], [], marker="s", ls="", color=ORANGE, label="Asset"),
            Line2D([], [], color=ORANGE, alpha=0.5, label="Asset stake"),
            Line2D([], [], color=GREEN, label="Stake in a firm"),
        ],
        loc="upper center",
        bbox_to_anchor=(0.5, 0.0),
        ncol=5,
    )
    ax.text(
        0.0,
        0.0,
        "Area: value. Line width: share of the issuer held.",
        transform=ax.transAxes,
        fontsize=7,
        color=MUTED,
    )
    solara.FigureMatplotlib(fig)


@solara.component
def FirmValues(model: Economy) -> None:
    """Draw each firm's book value as stacked sources, with failure costs below 0."""
    update_counter.get()
    table = firm_table(model)
    sources = table[["Cash", "Asset stakes", "Stakes in firms"]]
    sources = sources.assign(**{"Failure cost": -table["Failure cost"]})

    fig = Figure()
    ax = fig.subplots()
    # Pandas stacks negative values below zero, separately from positive ones.
    sources.plot.bar(
        stacked=True,
        ax=ax,
        color=[BLUE, ORANGE, GREEN, RED],
        width=0.7,
        edgecolor="white",
        linewidth=1,
        rot=0,
    )
    ax.set_title("Firm book value by source")
    ax.set_ylabel("Value")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=4)
    solara.FigureMatplotlib(fig)


@solara.component
def EconomyOverTime(model: Economy) -> None:
    """Draw the collected economy-wide data as four small charts."""
    update_counter.get()
    data = model.datacollector.get_model_vars_dataframe()

    fig = Figure()
    axes = fig.subplots(2, 2, sharex=True)
    (values, inflation), (structure, failures) = axes
    fig.suptitle("Economy over time", x=0.02, ha="left", fontsize=11)

    values.plot(data["book_value"], color=BLUE, label="Book")
    values.plot(data["market_value"], color=ORANGE, label="Market")
    values.set_title("Total firm value")
    values.legend(loc="upper left")

    inflation.plot(data["inflation"], color=BLUE)
    inflation.set_title("Inflation (book ÷ market)")

    structure.plot(data["integration"], color=BLUE, label="Integration")
    structure.plot(data["circularity"], color=ORANGE, label="Circularity")
    structure.set(title="Network structure (share, 0 to 1)", ylim=(0, 1.02))
    structure.legend(loc="upper left")

    failures.step(data.index, data["failures"], where="post", color=RED)
    failures.set(title="Failed firms", ylim=(0, len(model.firms)))
    failures.yaxis.set_major_locator(MaxNLocator(integer=True))

    # The x axis is shared; whole steps only, and a usable range at step 0.
    values.set_xlim(0, max(len(data) - 1, 1))
    values.xaxis.set_major_locator(MaxNLocator(integer=True))
    for ax in (structure, failures):
        ax.set_xlabel("Step")
    solara.FigureMatplotlib(fig)


@solara.component
def ShockPanel(model: Economy) -> None:
    """Show controls that turn on failures and cut some assets' revenue."""
    update_counter.get()
    # Firms hold mostly cash, so failures need a threshold close to 1.
    threshold = solara.use_reactive(0.98)
    cost = solara.use_reactive(0.3)
    factor = solara.use_reactive(0.2)
    assets_hit = solara.use_reactive(max(len(model.assets) // 2, 1))
    hit = min(assets_hit.value, len(model.assets))
    failures_on = model.thresholds is not None

    def apply_shock() -> None:
        if not failures_on:
            model.calibrate_failures(threshold.value, cost.value)
        model.shock_revenue(factor.value, model.assets[:hit])
        force_update()

    with solara.Card("Revenue shock", margin=0):
        solara.Markdown(
            "The first shock turns on failures, calibrated to firms' values at "
            "that moment: a firm fails when its market value falls below the "
            "**threshold** (a share of its current market value), and then "
            "loses the **cost** (a share of its current book value). The shock "
            "multiplies the revenue of assets A0 onward. Charts over time pick "
            "it up at the next step."
        )
        solara.SliderFloat(
            "Threshold",
            value=threshold,
            min=0.5,
            max=1.0,
            step=0.01,
            disabled=failures_on,
        )
        solara.SliderFloat(
            "Cost", value=cost, min=0.0, max=1.0, step=0.05, disabled=failures_on
        )
        solara.SliderFloat("Revenue ×", value=factor, min=0.05, max=1.0, step=0.05)
        solara.SliderInt(
            f"Assets hit (A0–A{hit - 1})",
            value=assets_hit,
            min=1,
            max=len(model.assets),
        )
        solara.Button("Apply shock", color="error", on_click=apply_shock)
        if failures_on:
            failed, total = int(model.valuation.failed.sum()), len(model.firms)
            solara.Text(f"Failure rule on. Failed firms: {failed} of {total}.")
        else:
            solara.Text("Failure rule off until the first shock.")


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
    "num_firms": Slider("Firms", 10, 2, 30, 1),
    "num_assets": Slider("Assets", 10, 2, 30, 1),
    "initial_cash": Slider("Starting cash", 1000.0, 100.0, 5000.0, 100.0),
    "trade_size": Slider("Shares per trade", 1.0, 0.5, 10.0, 0.5),
    "min_outside_shares": Slider("Outside float", 1.0, 1.0, 50.0, 1.0),
}

page = SolaraViz(
    Economy(seed=42),
    components=[
        (OwnershipNetwork, 0),
        (FirmValues, 0),
        (EconomyOverTime, 0),
        (ShockPanel, 0),
        (FirmTable, 1),
    ],
    model_params=model_params,
    name="Investment ABM",
)
page  # noqa: B018
