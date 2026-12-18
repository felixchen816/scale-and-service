# Store-level service and the cost of scale

**Current economics working paper** · [Who Bears a Shortfall?](who-bears-a-shortfall.pdf) · [LaTeX source](economics/main.tex) · [Replication guide and data map](ECONOMICS.md)

The current paper develops a model of service contracts, distinguishes accounting from resource costs and adds an analysis of actual shipment dates. The guide below documents the previous modeling edition and the experiments reused in the economics paper.

## Earlier modeling edition

[Read the second edition](store-service-v2.pdf) · [Open the Walmart M5 comparison](m5/explorer.html) · [Open the offline explorer](explorer.html) · [Inspect the company panel](../src/factory_twin/fixtures/companies.csv) · [See the six companies in the running app](http://127.0.0.1:8000/companies)

The paper asks what an aggregate 98% fill rate tells a planner about individual stores, then prices two service agreements. The numeric results are conditional on what counts as a unit, which stores share a promise, and when service is evaluated.

The [first edition](store-service.pdf) is preserved. The revision adds a separate replication using historical Walmart US sales. It tests the allocation rules under the same department and date conditions, then compares them under slightly higher supply. In 113 of 476 matched comparisons, using past shortages in the next allocation reduced units beyond allowance but left more store accounts below 98%. Across the full experiment both totals fell. The [replication plan](m5/design.md), [M5 setup](m5/README.md) and [fee and capacity calculations](m5/analysis.md) explain the scope and the raw data boundary.

## Evidence map

| Question | Where to look | What the numbers establish |
| --- | --- | --- |
| Did costs move with sales at six large chains? | [Annual figures and filing links](../src/factory_twin/fixtures/companies.csv), [yearly changes](results/annual_changes.csv), [methods](../docs/companies.md) | 18 company-years in millions of local currency. The primary cost line and broader alternative sometimes coincide. Every annual change is within a single reporting scope. |
| Which stores could miss a volume target? | [March ledger](results/ledger.csv), [store totals](results/stores.csv), [summary](results/service.csv) | A separate 40-store retailer supplies gross recorded sales. All shortages, performance, service rules and purchases are constructed. |
| Is the reserve achievable on the right dates? | [Four feasible plans](results/capacity_plans.csv), [28 calendar rotations](results/rotations.csv) | The minimum total and daily peak are attainable together for each of the two contracts under each of two shortage schedules. The optimum uses advance information. |
| Does more volume have the same effect as more separate guarantees? | [Service accounts](results/contracts.csv) and [all 780 possible pairs](results/pairs.csv) | The same requests are regrouped. Store codes are anonymous. Groups are constructed for the experiment. |
| Do the policy rankings transfer to historical Walmart volumes? | [Paired records](results/m5.csv), [summary](results/m5_summary.csv), [penalty sensitivity](results/m5_penalties.csv) | The same service clauses are applied to an additional retailer. Only product sales are observed. |
| What if production and truckloads are also constrained? | [54 factory runs](results/dispatch.csv), [cost definitions](../docs/scale.md) | A separate fictional 21-day beverage network uses the Scale & Service model. The prices and demand have no connection to the named companies or the sales panel. |

Open **explorer.html** directly in a modern browser. It works offline. Inspect Store 1006 in the March sample, then switch to the ten products and the late shortage. The high cost of day-one protection and the effect of small denominators arise for different reasons. Open the **Companies** page in the app to change annual cost definitions and download the reported and computed values. The [standard startup command](../README.md) runs Scale & Service on port 8000.

## Reproduce the analysis

The repository includes the anonymous sales extracts and the aggregate M5 results. To reproduce M5 allocations from source, follow the [M5 guide](m5/analysis.md). No network calls, accounts or credentials are used by the experiment. In the project root use Python 3.12. The factory schedule uses the app dependencies described in the [project setup](../README.md). For an isolated installation, run `uv sync --locked --python 3.12 --no-editable` first. The retail analysis, figures and checks otherwise use the Python standard library. Run without optimization so all checks execute.

```sh
.venv/bin/python research/retail/extract.py --check
.venv/bin/python research/study.py
.venv/bin/python research/contracts.py
.venv/bin/python research/dispatch.py
.venv/bin/python research/check.py
.venv/bin/python research/figures.py
.venv/bin/python research/explorer.py
.venv/bin/python research/replicate.py
.venv/bin/python research/m5_report.py
.venv/bin/python research/m5/explorer.py
.venv/bin/python scripts/verify_project.py
```

The [retail adapter notes](retail/README.md) give the pinned original file, changes, license and independent rebuild procedure. [Jimmy Smith, Retail Transactions and Stocks Data, v1 (2026)](https://doi.org/10.17632/27x8mjm8k4.1) is distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The date, store and product extracts and sales-derived outputs here retain that license. We grouped non-return sales, completed the selected dates and products with zeros, and added hypothetical shortages, schedules and outcomes. No endorsement is implied. The financial statements and cited research retain their own rights.

### Build the article

With a LaTeX distribution that includes pdfLaTeX, pgfplots and latexmk, compile the files in [paper](paper). The source ZIP has `main.tex` at its root. It contains the citations, diagrams and chart data. No external figures, Python process, shell escape or separate bibliography processor are needed to compile it.

```sh
cd research/paper
mkdir -p ../../dist/research-build
latexmk -pdf -interaction=nonstopmode -halt-on-error -outdir=../../dist/research-build main.tex
cp ../../dist/research-build/main.pdf ../store-service-v2.pdf
```

The prose and table entries describe this fixed run. To analyze different inputs, rerun the model and update the numeric statements and tables before distribution. The chart inputs regenerate with `figures.py` and `m5_report.py`.

## Reading the results

- In the sales files, **planned** is the original shortage, **bought** is reserve used before dispatch and **lost** is what remains. **failed** is the count strictly below the local threshold. **touched** counts any miss. **bottom_mean** averages the lowest tenth, rounding the group size up.
- **reserve** is the excess beyond allowances after a given assignment. It measures the units one would have had to restore in time. **pooled_min** uses that row's remaining losses. **structural**, **timed_min** and **prefix_min** start from the original planned shortage, allowing unrestricted allocation, dated allocation with a final test, and dated allocation with a cumulative test after each day, respectively. **final_peak** and **prefix_peak** are the smallest common daily limits. Fixed and variable rates in the paper are examples.
- Daily budget and extra-unit fields repeat for each store in the same dispatch. Count each daily figure once. **fixed1** to **fixed4** keep the original shortage schedule across weekly account resets. **week1** to **week4** calculate new weekly shortage schedules. **rotations** uses zero-based offsets. The one extra purchase occurs at offset 8, beginning March 9.
- In the dispatch output, **failed** uses a strict 100% store requirement, **below98** uses 98%, and **qualifies** checks 98% at chain level. **winner** is the lowest adjusted unit cost among eligible policies. A group can have no qualifying schedule. Expansion quotes are excluded from the simulated cost and compared separately.

## Verification

The M5 verifier independently evaluates the baseline stores, allocations and both capacity contracts in 621 base comparisons. The original verification scripts compare sharp count bounds against 4,137,000 integer allocations, both flow contracts against 17,000 small dated problems each, the March totals against a second allocation implementation, four plans against their total and peak constraints, the annual arithmetic against 18 company-years, and 54 dispatch comparisons against eligibility and cost checks. The matching exercise and counterexample are tested in `contracts.py`. The filing checks validate arithmetic against the curated data. They cannot establish audited performance of a simulated service rule.
