"""Interactive dashboard for the investment ABM.

Run it with:

    solara run app.py

Page 0 shows the model as it runs:
- Ownership network: firms, assets and who holds whom.
- Firm book value by source: cash, asset stakes and claims on other firms.
- Economy over time: total values, inflation, network structure, failures.
- Revenue shock: switch on failures and cut some assets' revenue.

Page 1 has the same firm numbers as a table.
"""

from __future__ import annotations

import math

import networkx as nx
import numpy as np
import pandas as pd
import solara
import solara.lab
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from mesa.visualization import Slider, SolaraViz
from mesa.visualization.utils import force_update, update_counter

from agents import Asset
from model import Economy

# ----------------------------------------------------------------- palette
# Categorical slots 1-3 in fixed order, plus a reserved status red for
# failures. Each theme gets its own steps rather than an automatic flip.
LIGHT = {
    "surface": "#fcfcfb",
    "ink": "#0b0b0b",
    "ink_secondary": "#52514e",
    "muted": "#898781",
    "grid": "#e1e0d9",
    "axis": "#c3c2b7",
    "series": ("#2a78d6", "#eb6834", "#1baf7a"),
    "critical": "#d03b3b",
}
DARK = {
    "surface": "#1a1a19",
    "ink": "#f0efec",
    "ink_secondary": "#c3c2b7",
    "muted": "#898781",
    "grid": "#2c2c2a",
    "axis": "#383835",
    "series": ("#3987e5", "#d95926", "#199e70"),
    "critical": "#d03b3b",
}

FIGSIZE = (6.4, 4.8)
LINE_WIDTH = 1.5  # points; about 2px on screen
# Value of an asset at its starting revenue, used to size asset nodes.
REFERENCE_ASSET_VALUE = Asset.REVENUE_MULTIPLE * 100.0


def use_palette() -> dict:
    return DARK if solara.lab.use_dark_effective() else LIGHT


def new_figure(colors: dict, **subplot_kwargs) -> tuple[Figure, object]:
    fig = Figure(figsize=FIGSIZE, layout="constrained", facecolor=colors["surface"])
    axes = fig.subplots(**subplot_kwargs)
    for ax in np.atleast_1d(axes).flat:
        style_axes(ax, colors)
    return fig, axes


def style_axes(ax, colors: dict) -> None:
    """Recessive chrome: hairline solid grid, no top/right spines, muted ticks."""
    ax.set_facecolor(colors["surface"])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(colors["axis"])
    ax.tick_params(colors=colors["muted"], labelcolor=colors["ink_secondary"], labelsize=8)
    ax.grid(axis="y", color=colors["grid"], linewidth=0.5)
    ax.set_axisbelow(True)
    ax.xaxis.label.set_color(colors["ink_secondary"])
    ax.yaxis.label.set_color(colors["ink_secondary"])


def style_legend(legend, colors: dict) -> None:
    legend.get_frame().set_linewidth(0)
    legend.get_frame().set_facecolor(colors["surface"])
    for text in legend.get_texts():
        text.set_color(colors["ink_secondary"])


# -------------------------------------------------------------- model reads
def firm_breakdown(model: Economy) -> dict[str, np.ndarray]:
    """Split each firm's book value into its sources (as of the last revalue)."""
    valuation = model.valuation
    cash = np.array([firm.cash for firm in model.firms])
    asset_values = np.array([asset.value for asset in model.assets])
    asset_stakes = model.graph.asset_holdings() @ asset_values
    claims = model.graph.cross_holdings() @ valuation.book
    # Whatever is left is the failure cost; it is zero for firms that have not failed.
    failure_cost = np.where(
        valuation.failed, valuation.book - cash - asset_stakes - claims, 0.0
    )
    return {
        "cash": cash,
        "asset_stakes": asset_stakes,
        "claims": claims,
        "failure_cost": failure_cost,
    }


def network_layout(model: Economy) -> dict:
    """Fixed positions: firms on an inner ring, assets on an outer ring.

    Positions depend only on the number of firms and assets, so nodes stay put
    from step to step and only sizes, colors and edges change.
    """

    def ring(nodes, radius, offset):
        count = len(nodes)
        return {
            node: (
                radius * math.cos(2 * math.pi * i / count + offset),
                radius * math.sin(2 * math.pi * i / count + offset),
            )
            for i, node in enumerate(nodes)
        }

    return {
        **ring(model.firms, 1.0, math.pi / 2),
        **ring(model.assets, 1.75, math.pi / 2 + math.pi / max(len(model.assets), 1)),
    }


# --------------------------------------------------------------- components
@solara.component
def OwnershipNetwork(model: Economy):
    update_counter.get()
    colors = use_palette()
    firm_color, asset_color, cross_color = colors["series"]
    graph = model.graph
    pos = network_layout(model)

    fig, ax = new_figure(colors)
    ax.set_axis_off()
    ax.set_aspect("equal")
    ax.set_title("Ownership network", loc="left", color=colors["ink"], fontsize=11)

    # Asset area tracks value against its starting value, so shocks visibly shrink it.
    asset_sizes = [
        float(np.clip(160 * asset.value / REFERENCE_ASSET_VALUE, 15, 600))
        for asset in model.assets
    ]
    # Firm area tracks book value relative to the average firm.
    book = model.valuation.book
    mean_book = book.mean() if len(book) and book.mean() > 0 else 1.0
    firm_sizes = [float(np.clip(300 * b / mean_book, 60, 1200)) for b in book]
    failed = model.valuation.failed
    nodes = [*model.firms, *model.assets]
    node_sizes = [*firm_sizes, *asset_sizes]

    asset_edges = [(u, v) for u, v in graph.g.edges if graph.kind(v) == "asset"]
    cross_edges = [(u, v) for u, v in graph.g.edges if graph.kind(v) == "firm"]

    def widths(edges):
        return [0.4 + 8.0 * graph.shares(u, v) / v.total_shares for u, v in edges]

    nx.draw_networkx_edges(
        graph.g, pos, edgelist=asset_edges, width=widths(asset_edges),
        edge_color=asset_color, alpha=0.35, arrows=False, ax=ax,
    )
    nx.draw_networkx_edges(
        graph.g, pos, edgelist=cross_edges, width=widths(cross_edges),
        edge_color=cross_color, alpha=0.85, arrows=True, arrowstyle="-|>",
        arrowsize=8, connectionstyle="arc3,rad=0.2",
        nodelist=nodes, node_size=node_sizes, ax=ax,
    )

    nx.draw_networkx_nodes(
        graph.g, pos, nodelist=list(model.assets), node_shape="s",
        node_size=asset_sizes, node_color=asset_color,
        edgecolors=colors["surface"], linewidths=1.5, ax=ax,
    )
    nx.draw_networkx_nodes(
        graph.g, pos, nodelist=list(model.firms), node_size=firm_sizes,
        node_color=[colors["critical"] if f else firm_color for f in failed],
        edgecolors=colors["surface"], linewidths=1.5, ax=ax,
    )
    nx.draw_networkx_labels(
        graph.g, pos, labels={firm: str(i) for i, firm in enumerate(model.firms)},
        font_size=7, font_color="#ffffff", ax=ax,
    )
    for i, asset in enumerate(model.assets):
        x, y = pos[asset]
        ax.annotate(
            f"A{i}", (x, y), xytext=(x * 1.13, y * 1.13), ha="center", va="center",
            fontsize=7, color=colors["ink_secondary"],
        )

    handles = [
        Line2D([], [], marker="o", linestyle="", markersize=8,
               markerfacecolor=firm_color, markeredgewidth=0, label="Firm"),
        Line2D([], [], marker="o", linestyle="", markersize=8,
               markerfacecolor=colors["critical"], markeredgewidth=0, label="Failed firm"),
        Line2D([], [], marker="s", linestyle="", markersize=7,
               markerfacecolor=asset_color, markeredgewidth=0, label="Asset"),
        Line2D([], [], color=asset_color, alpha=0.6, linewidth=2, label="Asset stake"),
        Line2D([], [], color=cross_color, linewidth=2, label="Stake in a firm"),
    ]
    legend = ax.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.01),
        ncol=5, fontsize=7, handlelength=1.5, columnspacing=1.0,
    )
    style_legend(legend, colors)
    ax.text(
        0.0, 0.0, "Area: value. Line width: share of the issuer held.",
        transform=ax.transAxes, fontsize=7, color=colors["muted"],
    )
    solara.FigureMatplotlib(fig)


@solara.component
def FirmValues(model: Economy):
    update_counter.get()
    colors = use_palette()
    parts = firm_breakdown(model)
    labels = [f"F{i}" for i in range(len(model.firms))]
    x = np.arange(len(labels))

    fig, ax = new_figure(colors)
    ax.set_title("Firm book value by source", loc="left", color=colors["ink"], fontsize=11)
    bottom = np.zeros(len(labels))
    series = zip(
        ("Cash", "Asset stakes", "Stakes in other firms"),
        ("cash", "asset_stakes", "claims"),
        colors["series"],
        strict=True,
    )
    for label, key, color in series:
        ax.bar(x, parts[key], width=0.7, bottom=bottom, color=color, label=label,
               edgecolor=colors["surface"], linewidth=1.0)
        bottom += parts[key]
    if parts["failure_cost"].any():
        ax.bar(x, parts["failure_cost"], width=0.7, color=colors["critical"],
               label="Failure cost", edgecolor=colors["surface"], linewidth=1.0)
        ax.axhline(0, color=colors["axis"], linewidth=0.8)
    ax.set_xticks(x, labels)
    ax.set_ylabel("Value")
    legend = ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=4, fontsize=8)
    style_legend(legend, colors)
    solara.FigureMatplotlib(fig)


@solara.component
def EconomyOverTime(model: Economy):
    update_counter.get()
    colors = use_palette()
    first, second, _ = colors["series"]
    df = model.datacollector.get_model_vars_dataframe()
    steps = np.arange(len(df))

    fig, axes = new_figure(colors, nrows=2, ncols=2, sharex=True)
    fig.suptitle("Economy over time", x=0.02, ha="left", fontsize=11, color=colors["ink"])
    (values, inflation), (structure, failures) = axes

    values.plot(steps, df["book_value"], color=first, linewidth=LINE_WIDTH, label="Book")
    values.plot(steps, df["market_value"], color=second, linewidth=LINE_WIDTH, label="Market")
    values.set_title("Total firm value", loc="left", color=colors["ink"], fontsize=9)
    style_legend(values.legend(fontsize=7, loc="upper left"), colors)

    inflation.plot(steps, df["inflation"], color=first, linewidth=LINE_WIDTH)
    inflation.set_title("Inflation (book ÷ market)", loc="left", color=colors["ink"], fontsize=9)

    structure.plot(steps, df["integration"], color=first, linewidth=LINE_WIDTH, label="Integration")
    structure.plot(steps, df["circularity"], color=second, linewidth=LINE_WIDTH, label="Circularity")
    structure.set_title("Network structure (share, 0 to 1)", loc="left", color=colors["ink"], fontsize=9)
    structure.set_ylim(0, 1.02)
    style_legend(structure.legend(fontsize=7, loc="upper left"), colors)

    failures.step(steps, df["failures"], where="post", color=colors["critical"], linewidth=LINE_WIDTH)
    failures.set_title("Failed firms", loc="left", color=colors["ink"], fontsize=9)
    failures.set_ylim(0, max(len(model.firms), 1))
    failures.yaxis.set_major_locator(MaxNLocator(integer=True))

    values.set_xlim(0, max(len(df) - 1, 1))  # shared x; avoids fractional steps at step 0
    for ax in (structure, failures):
        ax.set_xlabel("Step", fontsize=8)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    solara.FigureMatplotlib(fig)


@solara.component
def ShockPanel(model: Economy):
    """Turn on the failure rule (on the first shock) and cut some assets' revenue."""
    update_counter.get()
    # Firms hold mostly cash, so failures need a threshold close to 1.
    threshold = solara.use_reactive(0.98)
    cost = solara.use_reactive(0.3)
    factor = solara.use_reactive(0.2)
    assets_hit = solara.use_reactive(max(len(model.assets) // 2, 1))

    num_assets = len(model.assets)
    hit = min(assets_hit.value, num_assets)
    armed = model.thresholds is not None

    def apply_shock():
        if model.thresholds is None:
            model.calibrate_failures(threshold.value, cost.value)
        model.shock_revenue(factor.value, model.assets[:hit])
        force_update()

    with solara.Card("Revenue shock", margin=0):
        solara.Markdown(
            "The first shock turns on failures, calibrated to firms' values at "
            "that moment: a firm fails when its market value falls below the "
            "**threshold** (a share of its current market value), and then loses "
            "the **cost** (a share of its current book value). The shock "
            "multiplies the revenue of assets A0 onward. Charts over time pick "
            "it up at the next step."
        )
        solara.SliderFloat(
            "Threshold", value=threshold, min=0.5, max=1.0, step=0.01, disabled=armed
        )
        solara.SliderFloat("Cost", value=cost, min=0.0, max=1.0, step=0.05, disabled=armed)
        solara.SliderFloat("Revenue ×", value=factor, min=0.05, max=1.0, step=0.05)
        solara.SliderInt(
            f"Assets hit (A0–A{hit - 1})", value=assets_hit, min=1, max=num_assets
        )
        solara.Button("Apply shock", color="error", on_click=apply_shock)
        if armed:
            failed = int(model.valuation.failed.sum())
            solara.Text(f"Failure rule on. Failed firms: {failed} of {len(model.firms)}.")
        else:
            solara.Text("Failure rule off until the first shock.")


@solara.component
def FirmTable(model: Economy):
    update_counter.get()
    parts = firm_breakdown(model)
    valuation = model.valuation
    held_by_firms = model.graph.cross_holdings().sum(axis=0)
    df = pd.DataFrame(
        {
            "Book": valuation.book,
            "Market": valuation.market,
            "Price": valuation.price,
            "Cash": parts["cash"],
            "Assets": parts["asset_stakes"],
            "Firm stakes": parts["claims"],
            "Fail cost": parts["failure_cost"],
            "Held by firms %": 100 * held_by_firms,
            "Failed": ["yes" if f else "no" for f in valuation.failed],
        },
        index=[f"F{i}" for i in range(len(model.firms))],
    ).round(1)
    with solara.Card("Firms", margin=0):
        solara.DataFrame(df, items_per_page=max(len(df), 1), scrollable=True)


# --------------------------------------------------------------------- page
model_params = {
    "seed": {"type": "InputText", "value": 42, "label": "Random seed"},
    "num_firms": Slider("Firms", 10, 2, 30, 1),
    "num_assets": Slider("Assets", 10, 2, 30, 1),
    "initial_cash": Slider("Starting cash", 1000.0, 100.0, 5000.0, 100.0),
    "trade_size": Slider("Shares per trade", 1.0, 0.5, 10.0, 0.5),
    "min_outside_shares": Slider("Outside float", 1.0, 1.0, 50.0, 1.0),
}

economy = Economy(seed=42)
page = SolaraViz(
    economy,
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
