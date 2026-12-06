"""Colors and chart style shared by the dashboard and the experiment.

Importing this module applies the style to every Matplotlib figure.
"""

import matplotlib as mpl

# Series colors in a fixed order, plus a red reserved for failures.
BLUE, ORANGE, GREEN, VIOLET, MAGENTA, RED = (
    "#2a78d6",
    "#eb6834",
    "#1baf7a",
    "#8a5cd0",
    "#ee7fac",
    "#d03b3b",
)
TEXT, MUTED = "#52514e", "#898781"

# Light gridlines, no top or right spines, left-aligned titles, no legend frames.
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
