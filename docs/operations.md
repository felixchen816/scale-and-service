# Operating the planner

Run the [local app](../README.md#run-locally). Keep a copy of the input file, the selected policy and the relevant export together. The server does not keep a user database or send instructions to carriers, warehouses or machines.

## Replenishment meeting

**Set the service constraint first.** A 98% case fill target across the chain can still leave many individual stores without product. Use **Operating plan → Store totals** to inspect the lowest fill rates. Open a store to reconcile each SKU's opening balance, receipts, filled demand and closing inventory. Export the stock card for that outlet. Check unfilled requests in **Store deliveries** against same-day DC availability in **Production**. When the lane has positive lead time, check the earlier dispatch date as well as the stockout date.

**Compare the right costs.** Use **Reconcile** to distinguish period spend from inventory-adjusted cost. An option can spend less simply by using opening stock or shipping fewer cases. Inspect the same-load truck comparison and count lost cases. Test the supplier's actual tier structure against the [volume rule](scale.md) before entering prices. Review receiving hours, usable case volume, maximum safe truck loads, route compatibility, store space and perishability outside this model.

**Test growth.** On a simulated example, change Stores from 120 to 180 and choose Compare. Facilities and production limits stay fixed. New stores have opening inventory and follow the same route-grouping pattern. A different experiment increases Demand to 150% at the same 120 stores. In that experiment, opening inventory stays fixed. Use Test capacity to compare adding production with keeping the current limit under exactly the same demand. Enter a daily charge covering the costs you want to test. The incremental revenue threshold is a screening calculation. It excludes any costs you did not enter.

**Prepare a plan.** Use Export for the complete production, store allocation, truck load and exception files. Export selection in the ledger applies the current search across all pages. A truck number is local to a lane on a dispatch date. One delivery can occupy more than one truck. The production quantity is a daily target, with no assumption that a particular shift can complete it by a specific clock time. Use your actual routes and shift calendars in Factory dispatch to check that timing.

## Start with your records

Choose New empty network or New empty plan before replacing individual tables. Otherwise other example rows remain in the draft. A full exported workbook or JSON file replaces the whole draft. For an individual sheet, choose the table, select Import, choose a file or paste rows with the header, inspect the first value under each mapping and choose Use rows. Unmapped columns are discarded. Keep identifiers as text, especially leading zeros. For a table template download the headers in the import dialog. Enter costs without currency symbols or thousands separators. Price precision is one hundredth of the selected currency.

| Source export | Destination | What to check |
| --- | --- | --- |
| Distribution center overhead | Depots | Costs per day across the full window. Do not double count overhead in product prices. |
| Supplier terms and available supply | Production | One row per DC/SKU. Include opening DC stock and the real daily capacity ceiling. |
| Transport tariff | Lanes | One row per compatible stop group, its originating DC, truck size, lead days, trip and drop charges. |
| Store inventory snapshot | Outlets | One row per outlet/SKU with a single lane, opening cases, safety target, holding charge and base daily sales. |
| Store/SKU daily forecast or gross sales | Demand | Dated overrides replace base cases. Set base to zero for a complete daily feed. Check missing dates and returns before interpreting zeros. |
| Outstanding factory order list | Orders | Use quantity for the whole lot. Set ready when already packed. Otherwise set release, SKU and first remaining operation. |
| Routing and machine calendars | Routes, Stations, Stops | One routing per SKU, elapsed seconds, parallel machine counts and every non-working interval. |
| Shipping quotes | Quotes | Lane, service, cutoff, departure, elapsed transit minutes and total shipment charge. One quote per lane/service/departure. |
| Additional staffing or equipment | Capacity | Total parallel servers after the change and one extra charge per run. |
| Execution or proof-of-delivery records | Actuals | Join by original order ID. Retain the original snapshot, promised time and requested service. |

See the [workbook contract](workbooks.md) for sheet names and bounds. Browser CSV and TSV import handles UTF-8, quoted fields, doubled quotes, commas, tabs and semicolons. Prices, dates and identifiers are not guessed from locale. Empty CSV records are skipped. Validation row numbers refer to the displayed table, with the header counted as row 1. Save JSON or Excel to reproduce inputs. CSV downloads protect formula-like text with an apostrophe. Results include a fingerprint of the input representation. Changing a number to equivalent decimal text can change this fingerprint without changing any decision.

## Check a factory order

In the simulated dispatch case select WO-4626. A 195-unit lot takes 2,316 seconds of productive time. It finishes at 10:05:04 and packs by 10:20:04. Ten minutes of buffer puts it four seconds past the Ground cutoff. Nine minutes restores Ground eligibility, lowering the quoted plan charge from $1,036 to $921. The [observed production data](production-source.md) have much larger errors than four seconds. Do not reduce a real buffer on this evidence alone.

In Production history, load a station/SKU observation file and choose an as-of date. Review excluded rows, sample counts and held-out error. Preview the median or slower P90 elapsed rate and inspect the before/after values. Only matching station/SKU routes can change. Check for double-counted setup or downtime. Import actuals after the run. Forecast errors compare with the original requested policy, without using observed deliveries to choose an alternative.

In Delivery history, set an as-of day and inspect the schedule by mode, destination or month. The example uses shipment ID rather than item-row ID. Ten conflicting schedules are excluded. Pending shipments and missing freight remain separate from scored deliveries and priced charges. The historical freight field uses USD.

## Local HTTP contract

All paths in this table start with `/api/ops/`. POST JSON unless the input is a workbook. The browser maps CSV and TSV columns before posting. No external service is required.

| Method and suffix | Input | Result |
| --- | --- | --- |
| GET `schema` | None | Columns, limits, dispatch example and sample history rows |
| GET `networks/tea`, `networks/kitchen`, `networks/retail`, `networks/sales` | Optional `count=1…1000` for simulated networks only | Version 1 network JSON |
| POST `network` | Network, optional `?selected=pool-2` | All policies, volume sensitivity and selected operating ledgers |
| POST `stock-card?selected=pool-3` | Network fields plus outlet and sku | One daily inventory ledger |
| POST `expansion` | Object with data, added_pct and daily_cost | Before and after policies, incremental cost, revenue threshold and expanded inputs |
| POST `dispatch?compact=true` | Version 2 dispatch plan, optional selected ID | Plan summaries, requested and selected order traces, actuals comparison |
| POST `offers?selected=edd` | Dispatch fields plus order | Earliest eligible departure per service on this lane |
| POST `manifest`, `schedule` | Dispatch plan, optional selected ID | CSV with timestamps, charges or operation assignments |
| POST `production`, `deliveries` | Optional as_of and mapped rows. Send an empty object for the bundled analysis. | Historical summaries, records and exclusions |
| POST `sheet` | Raw XLSX, optional sheet name in query | Sheet choices, headers and data rows |
| POST `read-network`, `read-plan` | Raw XLSX | Editable network or dispatch data. Run the model to validate cross-table relationships. |
| POST `network-workbook`, `workbook` | Valid network or dispatch data | Reusable XLSX |
| POST `network-json`, `read-json` | Network or dispatch JSON | Checked input preserving long IDs for browsers |

The clock-based dispatch model returns UTC epoch seconds, elapsed seconds and integer hundredths of the selected currency. The scale model returns whole cases and integer hundredths, with fractional unit ratios for display. See [release limits and failure handling](release.md#contracts-and-input-limits). The original [teaching API](planning.md) remains separate.

```sh
base=http://127.0.0.1:8000/api/ops
curl -fsS "$base/networks/tea" -o beverage-network.json
curl -fsS -H 'Content-Type: application/json' --data-binary @beverage-network.json "$base/network" -o operating-plan.json
curl -fsS -H 'Content-Type: application/json' --data-binary @beverage-network.json "$base/network-workbook" -o beverage-network.xlsx
```
