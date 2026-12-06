# investment-abm

An agent-based model of circular investment among AI firms. Firms invest in
each other, and each investee commits to spend a share `k` of the investment
on the investor's products. After an investment phase, a demand shock hits and
failures spread. Firm values account for cross-holdings following Elliott,
Golub & Jackson (2014), "Financial Networks and Contagion".

## Getting started

The pinned requirements were built with Python 3.15.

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

## Code layout

| File            | Contents                                                          |
| --------------- | ----------------------------------------------------------------- |
| `firms.py`      | `Firm`: its own state and its investment rule                     |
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

One step is one quarter, a firm's reporting period. With the defaults, a firm
is valued at 2.5 years of end-user revenue (`MULTIPLE` = 10 steps), a purchase
commitment is paid over 2.5 years, and the investment phase lasts 12.5 years.

Steps 1 to `invest_steps` (default 50) are the **investment phase**. Each step:

1. Firms earn end-user revenue.
2. Buyers pay this step's purchase commitments.
3. Firms are revalued.
4. Firms invest, in random order.

The next step is the **shock**. Failures are switched on, end-user revenue falls
for some firms, and failures cascade.

After the shock, steps run as in the investment phase until `total_steps`
(default 100). Thresholds stay at their pre-shock levels, so more firms can fail
later. A failed firm stays failed and is frozen: it earns no end-user revenue,
its purchase commitments are cancelled, and it neither invests nor receives
investment.

### Firms

Each firm starts with 1,000 in cash, 100 shares held by outside investors, and
end-user revenue per step drawn from a lognormal distribution with mean 100.
End-user revenue is revenue from customers outside the network. It stays fixed
until the shock.

A firm keeps `MARGIN` (0.2) of its end-user revenue as cash. The rest pays
costs outside the network.

### Investment and purchase-back

Each step, a firm invests with probability `invest_prob` (default 0.2). It
puts `invest_share` (default 0.1) of its cash into another firm, picked with
probability proportional to that firm's book value, the value its shares are
priced at. This is how a value-weighted portfolio invests, and it is
preferential attachment (Barabási and Albert, 1999): larger firms attract more
investment and grow larger. Because book value counts cross-holdings, a firm
whose value is inflated by stakes also attracts more investment. With
`invest_by_value=False`, firms pick at random instead, the test rule in the
proposal.

`Economy.invest` makes the investee issue new shares to the investor, at its
book value per share, and the cash goes to the investee. In return, the
investee commits to spend `k × amount` on the investor's products, paid in
equal parts over the next `COMMITMENT_STEPS` (10) steps. With `k = 0` there
are no commitments: ordinary investment, the baseline.

Each payment goes to the seller in full, so a purchase moves cash from one
firm to another without creating or destroying any, as payments between
organizations do in EGJ. The goods bought are not modeled.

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
investors, so every commitment edge has a matching stake edge.

Whenever firms are revalued, `Economy.cross_holdings()` turns `ownership` into
the matrix `C`, and `Economy.owed()` turns `commitments` into the matrix `O`,
where `O[i, j]` is what firm j still owes firm i: `per_step` times
`steps_left`, summed over j's commitments to i.

### Valuation

A firm's own value is its cash, plus `MULTIPLE` (10) times its end-user
revenue per step, plus what other firms still owe it, minus what it still owes
them:

```text
own value = cash + MULTIPLE * end-user revenue + owed to the firm - owed by the firm
```

End-user revenue has no end date, so it is valued at a multiple. A purchase
commitment does: it is worth the payments still to come, `per_step` times
`steps_left`. It counts on both sides, for the seller as money owed to it and
for the buyer as money it owes, so signing a commitment leaves total value
unchanged, and each payment shrinks both sides by the same amount.

Because firms hold each other, book values `V` are solved together:

```text
V = C V + own value after failures    =>    V = (I - C)^-1 (own value after failures)
```

where `C[i, j]` is the fraction of firm j held by firm i. Own value after
failures subtracts each failed firm's failure cost `b`, and cancels failed
firms' commitments on both sides (see [Shock and failures](#shock-and-failures)).
A firm's market value is the part of its book value owned by outside
investors:

```text
market value = (1 - fraction held by other firms) * book value
```

Cross-holdings inflate total book value but not the economy's underlying
wealth: total market value always equals total own value minus failure costs.
The `inflation` measure (total book value / total market value) is the size of
that gap.

### Shock and failures

The shock cuts end-user revenue by `shock_size` (default 0.8) for a random
`shock_share` (default 0.3) of firms. Failure thresholds and costs are set from
values just before the shock, following EGJ's simulations:

- A firm fails when its market value falls below `threshold` (default 0.8)
  times its pre-shock market value: its threshold value.
- A firm that fails loses its threshold value (`b` above; EGJ's β = v̲).
  Market value counts no stake twice, so the cost depends only on the firm
  itself.
- A firm that fails cancels its purchase commitments: each firm it was buying
  from loses what it was still owed, and the failed firm no longer owes it.
  Value moves from the seller to the failed buyer; only failure costs destroy
  value.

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
| `circular_share`     | Total still owed under commitments / total own value     |
| `concentration`      | Herfindahl index of book values (1/n equal, 1 one firm)  |
| `integration`        | Average fraction of a firm held by other firms (EGJ's c) |
| `diversification`    | Average number of firms holding a firm (EGJ's d)         |
| `failures`           | Number of failed firms                                   |
| `contagion_failures` | Failed firms that the shock did not hit                  |
| `waves`              | Rounds of failure cascades so far                        |

and, for each firm, `book_value`, `end_user_revenue`, `circular_revenue` (the
per-step payments it is owed, for reporting only), `circular_share` (what it is
still owed / its own value), `shocked` and `failed`.

## Experiment

`python experiment.py` runs the model for `k` = 0, 0.25, 0.5, 0.75 and 1, with
20 seeds each, and prints the mean of each outcome by `k`. It saves to
`results/`:

- `runs.csv`: one row per run, with growth, inflation, circular share,
  concentration, integration and diversification at the end of the investment
  phase, failures, contagion failures, waves and value lost after the
  shock, and failures, contagion failures and waves at the end of the run
  (`_end` columns);
- `firms.csv`: one row per firm per run, with its growth, circular share,
  whether it was shocked, and whether it had failed after the shock
  (`failed`) and by the end (`failed_end`);
- `outcomes_by_k.png`: four outcomes plotted against `k`.

## Dashboard

`solara run app.py` opens a Mesa dashboard in the browser. The sidebar has
play, step and reset controls and the model parameters, which take effect on
Reset.

Page 0 shows a run as it goes:

- **Run**: the phase, and after the shock, which firms it hit and how many
  failed.
- **Stakes and purchase commitments**: firms on a ring. Stakes point from
  investor to investee and purchase commitments from buyer to seller, so a
  circular deal shows as a loop. Failed firms are red and shocked firms have a
  dark ring.
- **Firm book value by source**: cash, end-user revenue value, what other firms
  still owe it and stakes in other firms, with what it still owes and failure
  losses below zero.
- **Economy over time**: the collected data.

Page 1 lists the firms in a table.

Solara's hot reload can't re-import NumPy, so after editing the code, stop and
restart `solara run` instead of relying on the reload.

## Assumptions to revisit

The proposal leaves the investment rules, pricing and parameter values to be
settled in testing. The current choices:

- Investment targets are weighted by book value (or random, with
  `invest_by_value=False`), and each investment is a fixed share of cash.
- Investment doesn't raise a firm's end-user revenue, so firm size stays tied
  to end-user revenue and concentration can only move a little.
- One step is a quarter. The default investment phase (50 steps, 12.5 years)
  is longer than the AI investment boom; shorten `invest_steps` to match it.
- New shares are priced at the investee's book value per share.
- Purchases are transfers: the seller keeps the whole payment, and the goods
  bought are not modeled, so they don't raise the buyer's end-user revenue.
  Circular deals move value between firms but don't create or destroy it.
- A purchase commitment is valued at the payments still to come, with no
  discount, for both the seller and the buyer.
- Only a failed buyer stops paying. A shocked firm that survives keeps paying.
- The shock is one step. Firms carry on after it until `total_steps`.
- A failed firm keeps receiving payments others committed to it, and its
  end-user revenue still counts in its value, less its failure cost.
