"""Draw the poster's figures as vector SVG files in figures/.

Run from the repository root, after `python model/experiments.py` has saved
model/results/runs.csv:

    python products/presentation/make_figures.py

The figures are drawn at the size they are printed on the 48 x 36 in poster,
so their text is legible from a few feet away.
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUNS = ROOT / "model" / "results" / "runs.csv"
OUT = HERE / "figures"

sys.path.insert(0, str(ROOT / "model"))
from style import BLUE, MUTED, ORANGE, TEXT  # noqa: E402  (also applies the chart style)

COLUMN = 10.9  # width of one poster column, inches
plt.rcParams.update(
    {
        "font.family": ["Avenir Next", "Helvetica Neue", "Arial", "DejaVu Sans"],
        "font.size": 22,
        "axes.titlesize": 24,
        "axes.labelsize": 22,
        "xtick.labelsize": 20,
        "ytick.labelsize": 20,
        "legend.fontsize": 20,
        "axes.linewidth": 1.2,
        "grid.linewidth": 1.0,
        "lines.linewidth": 3,
        "svg.fonttype": "path",  # glyphs as outlines: prints the same anywhere
    }
)


def deal_diagram():
    """One circular deal: cash in, shares out, and purchases back."""
    fig, ax = plt.subplots(figsize=(COLUMN, 4.1))
    ax.set_xlim(0, 10)
    ax.set_ylim(0.3, 4.05)
    ax.axis("off")
    ax.grid(False)

    boxes = {"i": (0.2, "Investor $i$"), "j": (6.8, "Target $j$")}
    for x, label in boxes.values():
        ax.add_patch(
            FancyBboxPatch(
                (x, 0.9), 3.0, 2.8,
                boxstyle="round,pad=0,rounding_size=0.25",
                facecolor="#eef4fc", edgecolor=BLUE, linewidth=2.5,
            )
        )
        ax.text(x + 1.5, 2.3, label, ha="center", va="center", fontsize=28,
                color=TEXT, fontweight="bold")

    def arrow(y, x0, x1, color, text, dashed=False, below=False):
        ax.add_patch(
            FancyArrowPatch(
                (x0, y), (x1, y), arrowstyle="-|>", mutation_scale=34,
                color=color, linewidth=3.5, linestyle=(0, (5, 3)) if dashed else "-",
            )
        )
        dy, va = (-0.18, "top") if below else (0.18, "bottom")
        ax.text((x0 + x1) / 2, y + dy, text, ha="center", va=va,
                fontsize=23, color=TEXT)

    arrow(3.25, 3.3, 6.7, BLUE, "Cash $a$")
    arrow(2.3, 6.7, 3.3, MUTED, "New shares")
    arrow(1.55, 6.7, 3.3, ORANGE, "Purchases $ka$,\nover 10 quarters",
          dashed=True, below=True)
    fig.savefig(OUT / "deal.svg")
    plt.close(fig)


def results_by_k():
    """Mean outcomes by degree of circularity k, with 95% intervals."""
    runs = pd.read_csv(RUNS)
    g = runs.groupby("k")
    n = g.size()

    def mean_ci(col, scale=1.0):
        m = g[col].mean() * scale
        half = 1.96 * g[col].std() * scale / np.sqrt(n)
        return m.index.values, m.values, half.values

    fig, axes = plt.subplots(3, 1, figsize=(COLUMN, 11.4), sharex=True)
    dot = dict(marker="o", markersize=13, markeredgecolor="white",
               markeredgewidth=2, capsize=6, elinewidth=2.5, linewidth=3)

    ax = axes[0]
    k, m, h = mean_ci("circular_share", 100)
    ax.errorbar(k, m, h, color=BLUE, **dot)
    ax.set_title("Still owed under purchase commitments, % of own value",
                 loc="left", color=TEXT)
    ax.set_ylim(0, 2)
    ax.set_yticks([0, 0.5, 1, 1.5, 2])
    ax.set_yticklabels(["0", "0.5", "1", "1.5", "2%"])

    ax = axes[1]
    k, m, h = mean_ci("inflation")
    ax.errorbar(k, m, h, color=BLUE, **dot)
    ax.set_title("Inflation: total book over total market value",
                 loc="left", color=TEXT)
    ax.set_ylim(1.0, 1.15)
    ax.set_yticks([1.0, 1.05, 1.10, 1.15])
    ax.set_yticklabels(["1.00", "1.05", "1.10", "1.15"])

    ax = axes[2]
    offset = 0.012  # keep the two series' intervals apart
    k, m, h = mean_ci("failures")
    ax.errorbar(k - offset, m, h, color=BLUE, label="At the shock (step 51)", **dot)
    k, m, h = mean_ci("failures_end")
    ax.errorbar(k + offset, m, h, color=ORANGE, label="By the end (step 100)", **dot)
    ax.set_title("Failed firms, of 10", loc="left", color=TEXT)
    ax.set_ylim(0, 4)
    ax.set_yticks([0, 1, 2, 3, 4])
    ax.legend(loc="lower left", ncols=2, handletextpad=0.3, columnspacing=1.2,
              borderaxespad=0.2)

    axes[-1].set_xticks([0, 0.25, 0.5, 0.75, 1])
    axes[-1].set_xticklabels(["0", "0.25", "0.5", "0.75", "1"])
    axes[-1].set_xlabel("Degree of circularity, $k$", color=TEXT)
    axes[-1].set_xlim(-0.08, 1.08)
    fig.savefig(OUT / "results.svg")
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    deal_diagram()
    results_by_k()
    print(f"Saved figures to {OUT}")
