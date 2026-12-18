# Who Bears a Shortfall?

[Working paper](who-bears-a-shortfall.pdf) · [LaTeX](economics/main.tex) · [Retail rule explorer](m5/explorer.html) · [Earlier modeling edition](store-service-v2.pdf)

The paper studies what a distributor can save by combining service guarantees. It distinguishes fewer recorded violations on a fixed ledger, lower purchases required for compliance, and the decision to incur a penalty instead of purchasing capacity. Only the second directly measures a saving in physical slots. Statements about joint surplus depend on modeled disruption costs.

## Reproduce the current paper

Use Python 3.12 from the project root and a fresh copy of the archive. The commands rewrite generated tables and figure data. Leave assertions enabled. The main replication command uses the standard library only. Two earlier offline explorers illustrate specific dispatch rules. Neither solves the new contract design problem.

**Without a network connection.** The following command verifies the included shipment file and anonymous retail extracts, recomputes the settlement benchmark and 10,000 conditional assignments, rebuilds the cost calculations and all three chart files, and checks the published numbers against the aggregate tables.

```sh
python3 research/reproduce.py
```

**With the underlying Walmart files.** Use the [source adapter and pinned file digests](m5/README.md) to create the daily panel in a temporary directory, then run the following in the same shell.

```sh
python3 research/reproduce.py "$data_dir/panel.csv"
```

This additionally regenerates the M5 records and summaries, independently verifies the baseline results, checks store subsets and fixed partitions, measures incidence, and reruns the dated feasibility tests. The underlying daily product files and temporary panel are excluded from the archive. The [original local design](m5/design.md) covered the earlier M5 comparison. The new economic questions, shipment calculations, threshold grid, incidence analysis and robustness tests are exploratory extensions.

**Earlier inputs.** For the complete environment, including the separate factory example, follow the [project setup](../README.md). These commands also regenerate the supporting earlier tables and interactive HTML.

```sh
uv sync --locked --python 3.12 --no-editable
.venv/bin/python research/study.py
.venv/bin/python research/dispatch.py
.venv/bin/python research/contracts.py
.venv/bin/python research/check.py
.venv/bin/python research/figures.py
.venv/bin/python research/explorer.py
.venv/bin/python research/m5/explorer.py
.venv/bin/python scripts/verify_project.py
```

Run the economics replication again after changing any inputs. The TeX tables and prose describe this fixed run. Substituting new data requires updating them. The program checks for differences from the starting CSV and chart files.

**Article.** The source archive compiles independently, with main.tex at the root and a built-in author-year bibliography. Use pdfLaTeX, a TeX Live installation with newtx, natbib, pgfplots and standard LaTeX packages, and latexmk. No Python or external data access is needed for the article build. For the full replication package, run

```sh
cd research/economics
mkdir -p ../../dist/econ-build
latexmk -pdf -interaction=nonstopmode -halt-on-error -outdir=../../dist/econ-build main.tex
```

## Exhibit map

| Paper | Source or output | What to check |
| --- | --- | --- |
| Section 2, Table 1 | [Filing values](../src/factory_twin/fixtures/companies.csv), [changes](results/annual_changes.csv), [scope](../docs/companies.md) | Three years per firm. Use the last cost_m change within each firm. Reported costs have different accounting boundaries. |
| Section 3, Tables 2 and 9, Figure 1 | [Settlement code](settlement.py), [annual results](results/econ_ship_years.csv), [totals](results/econ_ship.csv), [conditional distribution](results/econ_ship_ref.csv) | Within-year scoring. The offset step holds total allowances fixed. The second step recomputes the integer pooled allowance. Timing, grace and conditional assignments are explicit. |
| Section 4 and Appendix A | [Flow solver](service.py), [cut checks](scale_economics.py), [vertex certificates](economics_test.py) | Compare a completed ledger with the minimum feasible reserve. With a fixed full account, subtract its own minimum from the separate minimum. |
| Section 5, Table 3 | [Fixed partitions](results/scale_econ.csv), [granularity](results/scale_econ_granularity.csv) | Means range over all unlabeled equal-size partitions. Each partition persists across all 476 comparisons. Subdividing a unit leaves the physical shortage unchanged. |
| Section 5, Table 4 and Figure 2 | [Calendar certificates](results/econ_certificates.csv), [scenario summaries](results/econ_design.csv) | fixed7, fixed14, main and fixed56 keep daily shortages fixed. days7, days14 and days56 instead rebuild them on each review calendar. delta labels change the shortage in basis points. p labels change the target and rate together. |
| Section 6, Tables 5 and 11, Figure 3 | [States](results/econ_states.csv), [cost grid](results/econ_cost.csv) | Column b is normalized beta. full is the joint optimum. state and uniform restrict the tariff to two positive charges. sorting and concentration sum to regret. Units are multiples of the assumed pair cost. |
| Section 7, Table 6 | [Matched runs](results/m5.csv), [summaries](results/m5_summary.csv), [verification](m5/verify.py) | The full-information row conditions on buying zero reserve and is verified for each possible single recipient. |
| Section 7, Tables 7–8 | [Incidence code](incidence.py), [fee aggregation](results/incidence.csv), [lagged sizes](results/incidence_size.csv) | Fee changes are carry minus daily, assessed before regrouping. Positive changes represent a cost to the payer. Store sizes are ranked by prior department sales. |
| Appendix C, Table 10 | [Small sample](retail/README.md), [rule comparisons](results/original_checks.csv), [timing](results/capacity_plans.csv) | March sample, with the original 40 stores held fixed. |
| Appendix D, Table 12 | [Dispatch alternatives](results/dispatch.csv), [definitions](../docs/scale.md) | Fictional 120-store scenario. The quote is excluded from expansion cost and compared against the other complete-service alternative. |

## Data and limits

- The [USAID source record and attribution](../docs/delivery-source.md) document the unchanged shipment export, archived data dictionary and CC BY-ND 4.0 terms. The analysis reports aggregate statistics. A recorded schedule may reflect revisions. No contract terms or product-specific delivery effects are inferred.
- [M5](https://github.com/Mcompetitions/M5-methods) supplies historical sales. A recorded unit is treated as a request for a processing slot, not a measured distribution-center order. Repeated stores and shared dates rule out an independent-sample interpretation of the comparison counts.
- [Jimmy Smith, version 1](https://doi.org/10.17632/27x8mjm8k4.1) supplies the anonymous 40-store records. The modified gross sales extracts and sales-derived results retain [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [extraction notes](retail/README.md) specify changes. The hypothetical capacity experiments are independent of the publisher.
- The six issuers supply financial context. They supply no cost parameters for the welfare example. Historical agreements illustrate actual contractual language. None establishes that these six companies use the modeled fees. The proposed field trial has not been run.
