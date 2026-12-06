# Prompt: Technical Annex, Problem Formulation and Model Design

Paste everything below the line into Claude Opus, run from the root of the
`investment-abm` repository (Claude Code, so it can read the files).

---

You are helping a three-person team at George Mason University write the
technical annex for their CSS 600 (Introduction to Computational Social
Science) term paper, *Firm Valuation and Financial Contagion in Circular
Investment Networks: An Agent-Based Model*. The model is a Python/Mesa
agent-based model of circular investment among AI firms, valued with the
cross-holdings framework of Elliott, Golub & Jackson (2014), "Financial
Networks and Contagion" (EGJ).

Write **two parts** of the technical annex, and only these two:

1. **Problem Formulation**
2. **Model Design**

Do not write the annex preamble, Initialization, Testing or Experiments
sections, and do not report results. Other people are writing those.

## 1. Read these first, in this order

| Source | Where | What to take from it |
| --- | --- | --- |
| Sample annex | `../context-investment/Sample Technical Annex.pdf` | The structure, depth and tone to imitate. Its "Problem Formulation" and its "Original Model and Purpose" + "Modifications" sections are the templates for your two parts. |
| EGJ paper | `../context-investment/elliott-et-al-2014-financial-networks-and-contagion.pdf` | The original model. Journal pages 3115–3153; PDF page = journal page − 3114. |
| Proposal | `../context-investment/Project Proposal.docx` | The team's research question, background on circular investment, and its reference list. |
| Model explainer | `../context-investment/model-explained.md` | A detailed walk-through of the code, the theory, and how each design choice lines up with EGJ and the proposal (Sections 4, 6, 7 and 8.3 are the most useful). Its EGJ page citations are already checked. |
| Code | `firms.py`, `assets.py`, `valuation.py`, `model.py`, `experiment.py` | **The source of truth** for what the model does, its parameters and their defaults. |
| Report | `report/report.qmd`, `report/body/method.qmd`, `report/references.bib` | The paper's notation, equation labels, existing citations and the asset-pricing (GBM) write-up. |
| README | `README.md` | A plain-language overview. Partly out of date (see Section 3). |

The `context-investment` folder sits next to the repository, at
`~/Desktop/context-investment/`, not inside it. `pdftotext` and poppler are
not installed; to read the PDFs, extract their text with `pypdf` in a
throwaway virtual environment in a scratch folder.

## 2. What the annex is

The sample annex documents a model that was adapted from an existing one:
it names the original model, states its purpose, then lists the
modifications and the parameters. Follow the same logic here, with EGJ as
the "original model". EGJ is an analytical model with simulations, not
published code, so say that the team built its model from scratch in Python
and took EGJ's valuation and cascade framework as the starting point.

The sample says it uses a modified version of the TRACE terminology (Grimm et
al., 2014) and the CSS 600 guidelines. The main paper follows the ODD
protocol (Grimm et al., 2020). Where natural, use ODD terms (purpose,
entities and state variables, process overview and scheduling) in Model
Design, but keep the sample's section names as the top-level structure.

## 3. Ground rules on accuracy

- **The code wins.** Where the README, docstrings, proposal or explainer
  disagree with the code, describe what the code does. The explainer's
  Section 7 lists the known disagreements; in particular:
  - A buyer's commitment payment goes to the seller **in full**. The
    `Economy.step` docstring saying the seller "keeps 20%" is wrong.
  - Targets are chosen in proportion to book value by default, not at random.
  - Valuation uses **O** (`Economy.owed()`), the amount still owed, not R.
  - EGJ have no cash payments between organizations; do not attribute the
    payment mechanism to them.
  - The failure cost is EGJ's β = v̲ (the threshold, "v underbar"), not
    "v_min".
- **The asset layer is in transition.** `assets.py` defines an `Asset`
  agent (EGJ's primitive assets, with revenue following a geometric Brownian
  motion), and `method.qmd` already describes it with EGJ's D matrix. Check
  whether `model.py` uses `Asset` when you write. If it still values each
  firm with `cash + MULTIPLE × end_user_revenue + owed to − owed by`,
  describe that as the current implementation and the Asset/D-matrix layer
  as the specification being integrated, and say so plainly. Do not
  describe the GBM layer as running in the model if it is not.
- Do not change any code. If you find a bug, mention it in your final
  report to me.
- **No invented facts.** Every statistic, date, dollar figure and quotation
  about the AI industry must come from a source in the proposal's reference
  list or `references.bib`. If you want a figure you can't source from
  those, write `[CHECK: ...]` instead of guessing. Do not invent references.
- **Copyright.** Paraphrase EGJ and the news sources. At most one short
  quotation (under 15 words) per source, in quotation marks with a page
  number.

## 4. Files and format

The report is Quarto with the `apaquarto` extension (APA 7). Write:

- `report/appendix/problem-formulation.qmd`
- `report/appendix/model.qmd` (replace its placeholder content)

Each file starts at heading level `##` (for example
`## Problem Formulation {#apx-problem}` and `## Model Design {#apx-model}`)
and uses `###` and `####` below that. They will sit under the
`# Technical Annex {#apx-a}` heading in `technical-annex.qmd`. Add the two
`{{< include ... >}}` lines to `technical-annex.qmd`, above its existing
`## Testing` section, and leave the rest of that file alone. Do not touch
the other placeholder appendix files.

Formatting:

- Cite with Pandoc keys: `@elliott2014`, `[@elliott2014, p. 3120]`. Add any
  missing entries to `report/references.bib`, built only from the proposal's
  reference list (with its DOIs and URLs). Use the existing key style
  (`authoryear`, lowercase), e.g. `fedenia1994`, `frost2026`.
- Equations as display math with labels prefixed `eq-apx-` (e.g.
  `{#eq-apx-book}`), so they don't clash with the `eq-` labels in
  `method.qmd`. Where an equation already appears in `method.qmd`, refer to
  it (`@eq-book`) rather than restate it, unless the annex needs the
  fuller form.
- Tables as Quarto pipe tables with captions and `tbl-` labels, APA notes in
  `apa-note=` where useful, the way `method.qmd` does `@tbl-asset`.
- Figures: there are none to include yet. Where the sample annex would have
  a figure (e.g. a diagram of a circular deal, the run schedule, EGJ's
  Figure 2), put a placeholder: `[Figure placeholder: what it should show]`.
- Code names in backticks (`Economy.invest`, `COMMITMENT_STEPS`).

## 5. Part 1: Problem Formulation

Target about 900–1,300 words. Mirror the sample: background and prior
approaches, then the specific question, then the objectives as a short list.

1. **Circular investment in the AI industry.** Define it as the proposal
   does: a firm invests in another and the investee commits to spend part of
   the money on the investor's products. Note the other names in the
   literature (circular investment relationships, circular financing
   arrangements, circular deals). Give the concrete cases from the proposal
   (Microsoft–OpenAI, Nvidia–OpenAI, Anthropic's investors as compute
   suppliers) and the BIS and IMF findings, each with its citation.
2. **Why it is a concern.** Double exposure to one counterparty (as supplier
   and as shareholder); inflated reported revenue and valuations; the IMF's
   warning about a market correction. Link to vendor financing (Brennan et
   al., 1988) as the older form of the same idea.
3. **What the literature on cross-holdings says.** Fedenia et al. (1994):
   cross-holdings count the same assets more than once. Vitali et al.
   (2011): a small, tightly linked core holds much of corporate value.
4. **EGJ as the foundation (the heaviest part).** Explain, in plain terms
   and with page citations:
   - organizations' values depend on primitive assets and on cross-holdings
     of each other (§I.A–B);
   - book value versus market value, and why book values double-count
     (§I.B, eq. 1–3);
   - discontinuous failure costs, which is what makes contagion possible
     (§I.C–D);
   - integration (how much of each organization others hold) and
     diversification (how many hold it), and their non-monotone effect on
     cascades (§II.C, §III);
   - the best-case cascade algorithm and hierarchies of failure (§II.B).
5. **The gap.** EGJ take the network and each organization's underlying
   value as given. They do not model how investment builds the network over
   time, nor purchase commitments that return part of the money. EGJ name an
   endogenous network as future work (§VI). This is the opening the model
   fills.
6. **The specific question and objectives.** State the research questions
   from `report/body/introduction.qmd` and the proposal: how the degree of
   circularity (k) affects valuation and failure cascades after an end-user
   demand shock, and how integration and diversification shape cascade size.
   Then list the objectives, as the sample does (e.g. model network
   formation through investment; separate end-user from circular revenue;
   measure growth, concentration and the spread of failures across k, with
   k = 0 as the baseline).

## 6. Part 2: Model Design

Target about 2,000–3,000 words plus tables. This replaces the sample's
"Original Model and Purpose" and "Modifications" sections. Suggested
structure:

### 6.1 Original model and purpose (EGJ)

What EGJ model, what questions they answer, what their simulations do
(n = 100, D = I, one organization's asset value dropped to zero, θ in
[0.8, 1], β = v̲, 1,000 simulations per point; §III.B, pp. 3137–3138), and
which of their outputs the team reuses (number of failures, waves).

### 6.2 Where the model meets EGJ

A table with one row per element: valuation formula, market value,
failure threshold, failure cost, cascade algorithm, integration and
diversification measures. Columns: *EGJ* (with section/page), *This
model* (with the code location), *Relationship* (Aligns / Adapts /
Departs). The explainer's Section 6 table is the starting point: check it
against the code, and shorten it for a reader of the paper.

### 6.3 Extensions and modifications

For each, say what changed, why, and what it implies. Order by
importance, as in the explainer's Section 8.3:

1. Endogenous network formation through an investment phase (EGJ take the
   network as given). The investment rule: invest with probability
   `invest_prob`, a share `invest_share` of cash, targets weighted by book
   value (preferential attachment), or random targets.
2. Purchase commitments: the circularity parameter k, `COMMITMENT_STEPS`,
   equal installments, and the second graph (`commitments`) alongside
   `ownership`.
3. How commitments enter valuation: as receivables and payables at their
   undiscounted remaining payments, so signing one leaves total value
   unchanged.
4. Cancellation of a failed buyer's commitments: a second channel of
   contagion that EGJ do not have. Say plainly that it is all-or-nothing,
   where EGJ's microfoundation (§I.E) rations claims in proportion to
   value.
5. Share issuance at book value per share, and its consequence: when k > 0,
   the investor gains and the investee's outside holders lose (explainer
   §4.6). State it neutrally as a property of the design.
6. Separating end-user revenue from circular revenue (the proposal's key
   design choice), with `MARGIN` applied to end-user revenue only.
7. The shock: a share of firms loses a share of end-user revenue, versus
   EGJ's single asset dropped to zero.
8. Time: one step is one quarter; two phases (investment, then shock).
9. The primitive-asset layer (`Asset`, GBM revenue, EGJ's D matrix), with
   its status as described in Section 3.

### 6.4 Agents, state variables and networks

Tables, as in the sample's Table 1 (*Variable / Description / Sample
value*), with an added *Implementation* column for the code name:

- `Firm` attributes and derived properties (index, cash, end-user revenue,
  total shares, shocked, book value, share price, owed to, owed by,
  circular revenue, failed).
- `Asset` attributes (if you describe the asset layer).
- The two graphs and their edge attributes, and the matrices built from them
  (C from `ownership`, O from `commitments`).

### 6.5 Process overview and schedule

One investment step in order (earn end-user revenue, pay commitments,
revalue, invest in random order), then the shock step, and why the order
matters (explainer §3.3). A numbered list plus a
`[Figure placeholder: ...]` for a flow diagram.

### 6.6 Valuation mathematics

Use the paper's notation from `method.qmd` (C, Ĉ, D, p, V, v, b) and map
the code's own value onto EGJ's Dp. Derive, with labelled equations:

- own value (current implementation) and how it plays the role of Dp;
- book value V = (I − C)⁻¹ own, the invertibility condition (outside
  holders always keep the original shares; EGJ fn. 15), and the Neumann
  series reading of why book values inflate;
- market value v = ĈV, and the identity that total market value equals
  total own value minus failure costs (EGJ's result that the columns of
  A = Ĉ(I − C)⁻¹ sum to 1);
- the failure rule f_i = 1 if v_i < v̲_i, v̲_i = θ v_i^pre, b_i = v̲_i;
- own value after failures, with cancellation of failed buyers'
  commitments (`valuation.py` module docstring);
- the cascade loop, in words or as an algorithm block;
- new-share pricing and the commitment per step (kA / `COMMITMENT_STEPS`).

Include a short worked example, at most one paragraph: the two-firm
example in the explainer (Section 5) or EGJ's two-organization example
(§I.G). Recompute any numbers you use from the code or by hand.

### 6.7 Parameters and outputs

- **Parameter table**: every `Economy` argument, every module constant in
  `model.py` (`MULTIPLE`, `MARGIN`, `COMMITMENT_STEPS`, `START_CASH`,
  `MEAN_REVENUE`, `REVENUE_SPREAD`) and the `Asset` defaults. Columns:
  *Symbol*, *Description*, *Implementation*, *Default*, *Source* (EGJ /
  proposal / team's choice). Read every default from the code, not the
  README.
- **Output table**: every data-collector column, model and agent level
  (`model.py`, `DataCollector`), with its formula and, where it is an EGJ
  quantity (c, d), the EGJ reference. Note that `contagion_failures` is a
  lower bound on contagion (explainer §7, item 9).

## 7. Style

- Academic but plain. Short sentences, active voice, past or present tense
  consistently, no hype ("groundbreaking", "crucial", "delve").
- Define every symbol the first time it appears.
- Say why for each design choice, not only what.
- Use "firm" for the model's agents and "organization" only when
  describing EGJ.
- No bullet-point walls in prose sections. Lists only for the schedule, the
  objectives and similar enumerations.

## 8. Before you finish

1. Check every number, default and code name you wrote against the code.
2. Check every EGJ page citation against the PDF text.
3. Run `quarto render report/report.qmd` and fix any errors from your
   files (broken cross-references, duplicate labels, bad citations).
4. Then report to me, briefly:
   - the files you created or changed;
   - every `[CHECK: ...]` and `[Figure placeholder: ...]` you left;
   - any place where the code, README, proposal and explainer disagreed,
     and which you followed;
   - whether the `Asset` layer is wired into the model.
