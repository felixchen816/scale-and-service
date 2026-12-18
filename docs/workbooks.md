# Excel exchange

Use a plain values-only `.xlsx` file. Remove unrelated or confidential tabs before upload. The complete file is submitted to the same server as the app and inspected in memory, including hidden worksheets. No spreadsheet program or hosted service is required. The server never executes spreadsheet formulas. CSV import remains available for wider or more complex files.

## Map a single sheet

The sheet endpoint accepts workbook bytes, with an optional `sheet` query selecting an exact name. It returns sheet names, selected name and rows as strings. Without a selection it reads the first tab. Put unique nonempty column labels in the first row. Blank data rows are skipped. The imported row numbers then refer to the compacted table. Dates and times become ISO text. A calendar date has no invented time zone. Use ISO text with an explicit UTC offset for ambiguous local times. Excel's numeric formatting can hide loss of leading zeros and precision. Store IDs and exact prices as text before importing.

## Restore a workspace

The exporter writes text cells, including leading zeros and formula-like labels, with URL and formula detection disabled. Keep every sheet name and header in the exported template for that workspace. Column order can change. Keep the header row even on empty tables. The importer skips unrelated tabs after checking them. Excel shared strings containing ambiguous `x005F_` tokens are rejected because a reader could silently change the identifier. Use CSV or JSON for those IDs.

### Dispatch

A version 2 dispatch plan uses eight sheets.

- `settings` contains a single row under `as_of`, `horizon`, `timezone`, `buffer_min` and `currency`.
- `orders`, `routes`, `stations`, `stops`, `quotes`, `changes` and `actuals` use the [canonical fields](../src/factory_twin/operations.py). Template cells use text formatting. Example dates, zones, quantities and rates are visible in the downloaded workspace.

The binary `read-plan` endpoint returns a version 2 input payload.

### Scale network

A version 1 network uses six sheets. Download the network workbook, edit the inputs and reopen it in the network workspace. Keep percentages in percentage points. For a service target of 98.5%, type `98.5` into a text cell. Excel's percentage format can store that value as `0.985`.

| Sheet | Headers | Row limit |
| --- | --- | ---: |
| `settings` | `version`, `start_date`, `days`, `scale_pct`, `target_pct`, `cadence_days`, `currency` | 1 |
| `depots` | `dc`, `daily_cost`, `holding` | 100 |
| `supply` | `dc`, `sku`, `capacity`, `on_hand`, `unit_cost`, `tier_cases`, `tier_cost` | 2,000 |
| `lanes` | `lane`, `dc`, `truck_cases`, `lead_days`, `truck_cost`, `drop_cost` | 500 |
| `outlets` | `outlet`, `lane`, `sku`, `on_hand`, `safety`, `holding`, `daily_cases` | 5,000 |
| `demand` | `outlet`, `sku`, `date`, `cases` | 25,000 |

Use version `1` and a calendar start date in `YYYY-MM-DD` format from 1970 through 2100. Set `days` to 1–90, `scale_pct` to 1–500 and `cadence_days` to 2–14, all whole numbers. Set `target_pct` to 0–100 with up to two decimals. Use one [supported currency](../src/factory_twin/operations.py) for all charges. For example, a 28-day run could use `1,2024-02-29,28,125,98.50,7,EUR`.

Keep the same text IDs across sheets. Supply rows refer to depots, lanes identify the serving depot, and each outlet belongs to one lane. Leave both tier fields blank if the supplier has no price tier. A dated demand row replaces the outlet's daily cases for that SKU on that day. If demand is constant, leave the `demand` sheet with just the header. The model also limits days times the combined number of outlet/SKU and supply rows to 60,000.

The `network-workbook` endpoint exports the workbook. The binary `read-network` endpoint restores a version 1 input payload. In Python, use `workbook(data, network=True)` and `read_plan(raw, network=True)`. The default mode handles dispatch.

Run the relevant planner to validate operational rules and recompute the comparison. Original ZIP metadata, unrelated tabs, layout, source histories and results do not carry over. Text normalization can change the input fingerprint even when the recomputed results are identical.

## Limits

| Check | Limit |
| --- | --- |
| Workbook size | 4 MiB compressed and 24 MiB expanded |
| ZIP directory | 80 members and 64 KiB |
| Sheets | 16, names up to 31 characters |
| Grid | 25,000 data rows plus a header, 64 columns per sheet |
| Total inspected cells | 200,000 across all sheets including gaps in each used rectangle |
| Text | 512 characters per source cell, 150 per mapped planning field |
| Shared text | 100,000 strings and 8 MiB XML |
| Decoded values | 8 MiB text budget over the selected tables |

The importer also bounds XML nesting, elements and formatting size. It checks all parts before reading sheet values. Files with macros, formulas, external references, links, named ranges, embedded objects, encryption, or unsupported workbook extensions require a fresh plain copy. Copy and paste **values only** into an empty workbook if necessary. Never include contact lists, credentials or sensitive records.

Run `.venv/bin/python -m pytest -q tests/test_workbooks.py` to verify the operational roundtrip, literal text, dates, sheet selection and resource bounds.
