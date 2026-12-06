# investment-abm

An agent-based model of circular investment among AI firms. Firms invest in
each other, and each investee commits to spend the investment on products, a
share `k` of it on the investor's products. After an investment phase, a
demand shock hits and failures spread. Firm values account for cross-holdings following Elliott,
Golub & Jackson (2014), "Financial Networks and Contagion".

## Getting started

The pinned requirements were built with Python 3.15. They also install on
Python 3.12 to 3.14 (but not 3.14.1) on Windows, macOS and Linux.

In VS Code, with no terminal commands, follow
[RUN_IN_VSCODE.md](RUN_IN_VSCODE.md). From a terminal:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run one model and print the start, the end of the investment phase and the
shock:

```bash
python main.py
```

Compare outcomes across values of `k` (see [Experiment](#experiment)):

```bash
python experiment.py
```

Or open the interactive dashboard in the browser (see [Dashboard](#dashboard)):

```bash
solara run app.py
```

`python app.py` starts the same dashboard.

## Code layout

| File            | Contents                                                          |
| --------------- | ----------------------------------------------------------------- |
| `agents.py`     | `Firm`: its own state and its investment rule                     |
| `model.py`      | `Economy`: the run's phases, and every operation between two firms |
| `valuation.py`  | `solve_values`: array math for firm values and failure cascades   |
| `experiment.py` | Runs every `k` and seed, and saves the results                    |
| `app.py`        | The Solara dashboard                                              |
| `style.py`      | Colors and chart style shared by the dashboard and the experiment |
| `main.py`       | Runs one model without the dashboard                              |

An agent method changes only that agent's own attributes. Anything that changes
two firms at once, such as an investment or a purchase, is a method on
`Economy`.

## Model

### A run

Steps 1 to `invest_steps` (default 50) are the **investment phase**. Each step:

1. Firms earn end-user revenue.
2. Buyers pay this step's purchase commitments.
3. Firms are revalued.
4. Firms invest, in random order.

The next step is the **shock**. Failures are switched on, end-user revenue falls
for some firms, failures cascade, and the run ends.

### Firms

Each firm starts with 1,000 in cash, 100 shares held by outside investors, and
end-user revenue per step drawn from a lognormal distribution with mean 100.
End-user revenue is revenue from customers outside the network. It stays fixed
until the shock.

A firm keeps `MARGIN` (0.2) of all revenue it earns as cash. The rest pays
costs outside the network.

### Investment and purchase-back

Each step, a firm invests with probability `invest_prob` (default 0.2). It
puts `invest_share` (default 0.1) of its cash into a randomly chosen other
firm, which is the simplest investment rule in the proposal.

`Economy.invest` makes the investee issue new shares to the investor, at its
book value per share, and the cash goes to the investee. In return, the
investee commits to spend `spend × amount` (default `spend` = 1) on products,
paid in equal parts over the next `COMMITMENT_STEPS` (10) steps. A share `k`
of that spending buys the investor's products, which makes the deal circular;
the rest goes to suppliers outside the network. With `spend` fixed, `k`
changes who is paid, not how much is spent: `k = 0` is the baseline, the same
spending with none of it circular. (The earlier rule, where the investee spent
`k × amount` on the investor and nothing otherwise, is `spend = k` with
`k = 1`.)

Outside investors never sell, so every firm always has some outside holders.

### The network

Firms are the nodes of two NetworkX graphs, one for each half of a circular
deal:

| Graph                        | Edge              | Edge attributes          | Becomes            |
| ---------------------------- | ----------------- | ------------------------ | ------------------ |
| `ownership` (DiGraph)        | investor → investee | `shares`               | `C`, cross-holdings |
| `commitments` (MultiDiGraph) | buyer → seller    | `per_step`, `steps_left` | `R`, purchases      |

An ownership edge appears at a firm's first investment in another and grows
with each later one. It never goes away, because firms never sell. Each
investment with `k > 0` adds one commitment edge in the opposite direction,
which is removed once the commitment is paid in full. One pair of firms can
have several commitments at once, so `commitments` is a MultiDiGraph.

A stake edge from i to j together with a commitment edge from j back to i is a
circular deal. Under the current rule an investee buys only from its own
investors, so every commitment edge has a matching stake edge. Purchases from
outside suppliers are not part of the network; they are kept in
`Economy.outside_purchases`.

`Economy.cross_holdings()` and `Economy.purchases()` turn the two graphs into
matrices with `nx.to_numpy_array` whenever firms are revalued. A firm's
circular revenue is the weighted in-degree of its node in `commitments`.

### Valuation

A firm's own value is its cash, plus `MULTIPLE` (10) times its end-user revenue
per step, plus the value of the commitments other firms owe it, minus the
value of the commitments it owes:

```text
own value = cash + MULTIPLE * end-user revenue + commitments owed to it - commitments it owes
```

Circular revenue is what other firms have committed to pay per step, the
total `per_step` on a firm's incoming commitment edges. It counts in value
from the step the commitment is signed. `commitment_valuation` sets how a
commitment is valued:

- `"recurring"` (default): like end-user revenue, at `MULTIPLE` times its
  payment per step until the last payment. The buyer books nothing for what it
  owes.
- `"contracted"`: only the payments still due, discounted at `1 / MULTIPLE`
  per step (the rate at which `MULTIPLE` is the value of revenue that never
  ends). The buyer books the same amount as a liability, for purchases from
  other firms and from outside suppliers alike.

Keeping the two kinds of revenue apart shows how much of a firm's value depends
on circular flows, and comparing the two valuations shows how much of that, and
of the contagion, comes from valuing circular revenue as if it recurred.

Because firms hold each other, book values `V` are solved together:

```text
V = C V + own - b f - L f    =>    V = (I - C)^-1 (own - b f - L f)
```

where `C[i, j]` is the fraction of firm j held by firm i and `f` marks failed
firms. A firm's market value is the part of its book value owned by outside
investors:

```text
market value = (1 - fraction held by other firms) * book value
```

Cross-holdings inflate total book value but not the economy's underlying
wealth: total market value always equals total own value minus failure losses.
The `inflation` measure (total book value / total market value) is the size of
that gap.

### Shock and failures

The shock cuts end-user revenue by `shock_size` (default 0.8) for a random
`shock_share` (default 0.3) of firms. Failure thresholds and costs are set from
values just before the shock:

- A firm fails when its market value falls below `threshold` (default 0.8)
  times its pre-shock market value.
- A firm that fails loses `failure_cost` (default 0.3) times its pre-shock
  book value (`b` above).
- A firm that fails cancels its purchase commitments, so each firm it was
  buying from loses the value of what it was still owed (`L` above): `MULTIPLE`
  times that revenue under recurring valuation, the payments still due under
  contracted valuation. The failed firm's own commitments stay on its books.

Losses reach other firms along both graphs: through ownership edges, as in
EGJ, and through cancelled commitment edges. Failures are found in waves until
no new firm fails.

### Collected data

After each step, the data collector records, for the economy:

| Column               | Meaning                                                  |
| -------------------- | -------------------------------------------------------- |
| `book_value`         | Total book value of all firms                            |
| `market_value`       | Total market value of all firms                          |
| `inflation`          | `book_value / market_value`                              |
| `circular_share`     | Share of firms' own value that comes from commitments    |
| `concentration`      | Herfindahl index of book values (1/n equal, 1 one firm)  |
| `integration`        | Average fraction of a firm held by other firms           |
| `failures`           | Number of failed firms                                   |
| `contagion_failures` | Failed firms that the shock did not hit                  |
| `waves`              | Rounds of the failure cascade                            |

and, for each firm, `book_value`, `end_user_revenue`, `circular_revenue`,
`circular_share`, `shocked` and `failed`.

## Experiment

`python experiment.py` runs the model for both commitment valuations, for `k` =
0, 0.25, 0.5, 0.75 and 1, with 200 seeds each (about a minute), and prints the
mean of each outcome by valuation and `k`. Runs with the same seed make the
same investment choices and shock the same firms at every `k` and valuation,
so they can be compared seed by seed. Failures are rare events: with 20 seeds,
the effect of `k` on failures came out about twice its 200-seed size. It saves
to `results/`:

- `runs.csv`: one row per run, with growth, inflation, circular share and
  concentration at the end of the investment phase, and failures, contagion
  failures, waves and value lost after the shock;
- `firms.csv`: one row per firm per run, with its growth, circular share,
  and whether it was shocked and failed;
- `outcomes_by_k.png`: six outcomes plotted against `k`, one line per
  valuation.

## Dashboard

`solara run app.py` (or `python app.py`) opens a Mesa dashboard in the
browser. The sidebar has play, step and reset controls and the model
parameters, which take effect on Reset. Render Interval sets how many steps
each Step or play tick takes; steps after the shock do nothing.

Page 0 shows a run as it goes:

- **Run**: the phase, and after the shock, which firms it hit and how many
  failed.
- **Stakes and purchase commitments**: firms on a ring. Stakes point from
  investor to investee and purchase commitments from buyer to seller, so a
  circular deal shows as a loop. Failed firms are red and shocked firms have a
  dark ring.
- **Firm book value by source**: cash, end-user revenue value, circular revenue
  value and stakes in other firms, with commitments owed (under contracted
  valuation) and failure losses below zero.
- **Economy over time**: the collected data.

Page 1 lists the firms in a table.

Solara's hot reload can't re-import NumPy, so after editing the code, stop and
restart `solara run` instead of relying on the reload.

## Assumptions to revisit

The proposal leaves the investment rules, pricing and parameter values to be
settled in testing. The current choices:

- Investment is random: random firm, fixed share of cash.
- New shares are priced at the investee's book value per share.
- Purchases are pure cost to the buyer: they don't raise its end-user revenue.
  With spending fixed across `k`, this no longer biases the comparison, but it
  sets the level of growth: under contracted valuation, total value shrinks
  during the investment phase at `k = 0`.
- Under recurring valuation, circular revenue is valued at the same multiple as
  end-user revenue. Contracted valuation is the alternative.
- A failed firm's own commitments stay on its books; only its sellers lose.
- Only a failed buyer stops paying. A shocked firm that survives keeps paying.
- The shock is one step and ends the run, as in EGJ's one-shot cascade.
