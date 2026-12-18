# Replaying the historical Walmart panel

[Read the revised paper](../store-service-v2.pdf) · [Explore 476 paired comparisons offline](explorer.html) · [See the design](design.md) · [Get the source and verify its fingerprint](README.md)

## Read the main comparison

In the [M5 historical sales](https://doi.org/10.1016/j.ijforecast.2021.11.013) panel, 4,760 store–department agreements cover 65,434,799 recorded units. The baseline simulation withholds 1,308,458 slots. The rows below compare carry forward against daily proportion within the same department and 28-day period. Each cell counts those matched comparisons.

| Failed agreements H under carry | Fewer excess units R | Same R | More R | Total |
| --- | ---: | ---: | ---: | ---: |
| Fewer | 221 | 0 | 0 | 221 |
| Same | 141 | 1 | 0 | 142 |
| More | 113 | 0 | 0 | 113 |
| Total | 475 | 1 | 0 | 476 |

Total failures fall from 2,298 to 2,104 and excess units from 4,727 to 2,104. In 113 cases the two measures point in opposite directions. Select **Hobbies 1** in the [explorer](explorer.html) and inspect the first period. Carry adds one failure and removes four excess units. If each excess unit costs $5, a $20 fee per failure makes the rules equally costly in that period. At a $25 fee, daily proportion costs less locally while carry costs less over all 476 comparisons. This is a hypothetical charge.

In the 1.9% shortage scenario, none of the 476 comparisons has a reversal. The analysis holds the contractual threshold fixed. Even there the lowest fill worsens in 260 cases, all of which still meet the threshold at every store under both rules.

The fixed-shortage pooling comparison, the check excluding Hobbies 2 and the illustrative prices are follow-up analyses. For the forecast example, the tariff is assessed at each period’s realized peak. Summing those billed peaks gives 150 under daily protection and 129 with full information in the 68 pooled periods at matched shortages. Activations total 261 under both, so a charge of $100 per peak unit gives a retrospective difference of $2,100. An advance booking with uncertain demand needs a separate analysis.

## Two ways to reproduce the exhibits

Use Python 3.12 from the repository root. The study code in this section uses the standard library. The competition's raw product data and full daily panel are excluded from the archive. They are unnecessary for inspecting the paired results.

**From the aggregate results.** Run the following to check all paired result keys, identities, summary cells and the fixed numerical examples in Section 8, rebuild the fee calculations and chart inputs, and generate the interactive companion. The second program writes a standalone local HTML file. The article can also be compiled directly from the supplied Overleaf source ZIP.

```sh
python3 research/m5_report.py
python3 research/m5/explorer.py
```

**From the original M5 data.** First build the temporary panel using the [two-file adapter](README.md). In the same shell, run the following. The verification code uses a separate allocation implementation and an independent flow network.

```sh
python3 research/replicate.py "$data_dir/panel.csv"
python3 research/m5/verify.py "$data_dir/panel.csv"
python3 research/m5_report.py
python3 research/m5/explorer.py
```

Running `replicate.py` without a panel only reruns the original 40-store sensitivity checks. No part of the retail replay infers the companies' orders, logistics costs or store performance. The financial observations are from a different period and do not determine the M5 input parameters.

## Reading the files

- [m5.csv](../results/m5.csv) contains one row per paired comparison. Blocks 1–68 are the main set. Block 69 is the subsequent four weeks, excluded from the primary comparison. Each block contains 7 departments × 5 scenarios plus two pooling checks. There are 2,553 rows, including 621 baseline comparisons across all three scopes.
- [m5_summary.csv](../results/m5_summary.csv) groups the paired comparisons by sample, scenario, scope and department. In the department scope the ALL row already includes the seven individual departments. The suffixes lt, eq and gt count pairs where carry is lower than, equal to or greater than daily. A lower H or R is better. A higher worst fill is better. A reversal requires higher H and lower R at the same time. Neither ties nor the opposite direction qualify.
- [m5_periods.csv](../results/m5_periods.csv) sums changes across departments within one time block. The number of reversals in those seven pairs can differ from the sign of the combined totals.
- [m5_penalties.csv](../results/m5_penalties.csv) compares uniform use of each rule at 31 illustrative fee ratios. Charges are multiples of a positive fee g per unit beyond the store allowance. A fee h per failed agreement is additional. The switch point, when it exists, concerns total charges, not the majority vote over individual comparisons.
- [m5_prices.csv](../results/m5_prices.csv) describes a separate sensitivity calculation. For each supply level and fee ratio, compare the less expensive of the two rules applied uniformly across all department-periods. Divide the fee reduction by the difference in total available units. This is a retrospective break-even amount, in units of g, per additional regular unit. It treats the supply profiles as packages. Rounding can move the dates of shortages as well as their total. It excludes sales contribution, waste, holding, setup charges and the cost of reserving peak capacity.
- [original_checks.csv](../results/original_checks.csv) tests the same five scenarios on the preceding 40-store sample. [rotation_peaks.csv](../results/rotation_peaks.csv) checks daily peak and total service jointly in the original date rotations.

## Quantities and caveats

Each active store in a department can lose at most the floor of its 28-day units divided by 50. The number below threshold is H. Units beyond the allowance are R. Unused allowances are U. The deep column counts excess units after each store's first unit beyond the allowance. It equals R minus H. In particular, a store missing three more units than allowed contributes one failure, three excess units and two units beyond the first breach.

The base scenario uses a 200-basis-point planned shortage, applied cumulatively and differenced by day. Daily proportion apportions deliveries once a day. Carry forward assigns each missed unit to the largest gap between the cumulative allowance before rounding and the losses so far, among stores with remaining requests. Spare10 and spare50 change the planned shortage to 190 and 150 basis points, leaving the store target at 98%. Reverse changes the tie order in both rules. Exact keeps daily proportion unchanged and uses cumulative exact daily shortage shares in the carry priority.

The department scope treats each department as a separate pool. Matched combines the store requests across departments while preserving the original sum of the daily shortages. Pooled recomputes the daily shortages on all departments together. Comparing department and matched results changes both who can share a slot and which orders can offset one another. Both changes matter when interpreting the result. The separate 40-store grouping exercise keeps the physical pool fixed.

For the base scenario, end and prefix give exact dated minimum totals and peaks for the period-end and daily cumulative clauses. The lb fields relax the assignment constraints by checking only the cumulative capacity of the full store group. The guard follows the online protected rule. Minimum total and minimum peak must both match to count as jointly optimal. Peak sums in the summary add the limits one would buy separately for each agreement period and department. They are not the peak of one shared facility.

The two summary panels rely on repeated observations from the same stores and shared dates. No significance test treats the department-periods as independent samples. This tests an allocation mechanism. The records cannot establish which rule Walmart uses or how the next cycle will turn out.
