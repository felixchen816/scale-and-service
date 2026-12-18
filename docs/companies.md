# Reading the six-company comparison

Open **Company data** from the planner or go to [the local comparison](http://127.0.0.1:8000/companies). Select a company for its three years of figures, fiscal closing dates, operating questions and filing references. The page reads the [bundled data](../src/factory_twin/fixtures/companies.csv) and works offline. Opening the linked filings requires a connection.

The planner and the company comparison answer different questions. Annual filings show how reported costs moved relative to revenue. To test a dispatch policy, enter actual operating inputs such as demand, truck capacity, freight rates and supplier limits in the [replenishment planner](scale.md). The annual reports do not supply those inputs.

## Why the cost line matters

For Mixue, transportation rose 28.51% in FY2025 while revenue rose 35.16%. Transportation went from 3.14% to 2.98% of revenue. Holding the FY2024 ratio constant at FY2025 revenue gives CNY 1,052.35 million. Reported transportation of CNY 1,000.558 million was CNY 51.80 million below that benchmark. Switching to **Peer comparison** shows total cost of sales moving in the opposite direction, up 131.95 basis points as a share of revenue. One expense line can give a misleading picture of the whole business.

| Company | Selected costs | Sales denominator | Latest year-end count | Change in share vs prior year |
| --- | --- | --- | ---: | ---: |
| [Mixue](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0423/2026042301901.pdf) | Transportation | Group revenue | 59,823 | −15.43 bp |
| [Guming](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0424/2026042401575_c.pdf) | Cost of sales | Group revenue | 13,554 | −243.53 bp |
| [McDonald’s](https://www.sec.gov/Archives/edgar/data/63908/000006390826000035/mcd-20251231.htm) | Food and paper | Company-operated restaurant sales | 45,356 | +40.42 bp |
| [Yum China](https://www.sec.gov/Archives/edgar/data/1673358/000119312526082824/yumc-20251231.htm) | Food and paper | Company-operated restaurant sales | 18,101 | −50.17 bp |
| [Walmart](https://www.sec.gov/Archives/edgar/data/104169/000010416926000055/wmt-20260131.htm) | Cost of sales | Consolidated net sales | 10,955 | −7.65 bp |
| [Target](https://www.sec.gov/Archives/edgar/data/27419/000002741926000016/tgt-20260131.htm) | Supply chain and digital fulfillment | Consolidated net sales | 1,995 | +3.88 bp |

The latest fiscal year for each of the first four companies ended December 31, 2025. Walmart FY2026 and Target FY2025 both ended January 31, 2026. Target FY2023 had 53 weeks. Counts are system stores, restaurants or retail units at year-end. They do not measure orders, throughput or average stores operating during the year. Mixue includes FULU from December 2025. McDonald’s total restaurant count increased by 1,879 while its company-operated count fell by six. Only the latter group contributes to the selected restaurant cost and sales lines.

**Peer comparison** uses cost of sales at both drink chains and both retailers and keeps food and paper at the restaurant chains. Even similarly named costs can have different accounting boundaries. For example, Target includes some outbound labor and shipping in its fulfillment line while recording inbound freight elsewhere. Walmart records most US and international distribution center occupancy costs outside cost of sales. Prices, acquisitions, channel mix and input markets can also change the ratios. These data cannot identify a causal effect of scale.

## Reproducing the results

- `/companies.csv` provides 18 observations with calendar dates, fiscal years, reported values and page references. The suffix `_m` means millions of the named currency. Original RMB thousands were divided by 1,000. USD amounts are reported in millions. There is no inflation or currency conversion.
- `/companies/analysis.csv` adds derived measures. For peer definitions use `/companies/analysis.csv?basis=paired`. Both retain the original cost line as `cost_m`. Use `selected_cost_m` and `selected_scope` for the calculation in the chosen view.
- Within each company, divide selected cost by sales to get a share. Multiply by 100 for `cost_share_pct`. Multiply the annual difference in unrounded shares by 10,000 for `change_bp`. Growth rates equal 100 times the current value divided by the prior value, minus 100.
- Multiply the prior share by current sales for `static_share_cost_m`. Subtract that benchmark from the selected cost to get `residual_m`. Negative values mean the reported bill came in below the benchmark. This calculation alone cannot establish realized savings.
- Calculations use decimal arithmetic before rounding. Exported derived values have at most six fractional digits. Yearly changes are blank in the first year. Company-operated counts and growth are populated only for the two restaurant chains.

The [calculation code](../src/factory_twin/companies.py) and [tests](../tests/test_companies.py) cover both definitions, including the direction of each difference.
