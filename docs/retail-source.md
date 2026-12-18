# A 40-store retail replay

Adapted from Jimmy Smith (2026), [Retail Transactions and Stocks Data, version 1](https://data.mendeley.com/datasets/27x8mjm8k4/1), Mendeley Data, published April 27, 2026, [DOI 10.17632/27x8mjm8k4.1](https://doi.org/10.17632/27x8mjm8k4.1). The publisher describes the release as a sample from a retail business with 40 stores and 2,326 SKUs across three divisions. Both the source and these extracts use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep the author, links, license and description of changes with copies. No endorsement is implied.

This replay uses two weeks of recorded sales and a preceding inventory observation for three footwear SKUs. The retailer is unnamed. Only the store and item codes, quantities and sales dates came from this release. Distribution policies, costs, delivery schedules, supplier terms and any additional stores in a scenario are assumptions. The results cannot establish what a particular chain spends, saves or would sell.

## Reading the numbers

| Product No | Dec 10 on hand | Dec 11–24 gross sales | Dec 13 gross sales | Store-days with a sale |
| --- | ---: | ---: | ---: | ---: |
| PROD-140871 | 375 | 248 | 17 | 172 |
| PROD-175334 | 268 | 270 | 266 | 44 |
| PROD-175338 | 313 | 315 | 312 | 43 |
| **Total** | **956** | **833** | **595** | **259** |

The 259 positive observations count each store, SKU and day separately. The other 1,421 combinations had no recorded positive sale. The 595 units on December 13 account for 71% of volume. A policy based on the average of these 14 days can perform poorly around such a spike. The sample intentionally includes a high-volume period and ranks items using that same period. Use it for replay and sensitivity tests. A prospective forecast evaluation would need earlier selection and training data plus an untouched validation period.

## How the extracts were made

- **[retail.csv](../src/factory_twin/fixtures/retail.csv)** contains 1,680 rows. The adapter uses `Transaction Date` from December 11 through 24, 2025, inclusive, and groups by `Store` and `Product No`. It sums whole `Qty Sold` values where `Is Return` equals 0. Returned units are omitted. Rows may cover several transactions, so multiplying quantities by `Number of Transactions` would overstate volumes. Product IDs come from the dedicated identifier field even when a different code appears in the description.
- The adapter selects the top three products by gross units over the window, breaking ties by product code. It requires a positive sale of some item at every store on each of the 14 days and at least one sale of every selected item at every store within the window. It fills an absent selected item sale with zero recorded units only after these checks. The `demand` field is a sales proxy. Availability, stockouts, missed sales and incomplete reporting can all affect it. Zero does not establish zero shopper demand.
- **[opening_stock.csv](../src/factory_twin/fixtures/opening_stock.csv)** contains one row per selected store and SKU. The adapter uses the unique inventory interval with `Start Date ≤ 2025-12-10 ≤ End Date`, treating both dates as inclusive. Nine matching intervals end that day. It takes the whole-unit `Qty on hand` from each match and refuses duplicates and gaps. Later intervals are excluded. Both files have calendar dates without times or time zones. Using December 10's recorded inventory as the opening balance for December 11 assumes no intervening movement. The observation time, overnight replenishment and when these records became available are unknown.
- The files describe historical sales and a starting point. They omit receipts, transfers, returns to stock, subsequent balances, prices and costs. Gross sales can exceed the opening balance. An unmet unit in a replay measures a shortfall against recorded sales under the selected assumptions. It cannot prove a historical stockout or a recoverable lost sale.

## Reproduce and verify

The app works offline. This command checks both bundled files against their expected SHA-256 digests.

```sh
.venv/bin/python scripts/prepare_retail.py --check
```

For an independent rebuild, use the public version 1 [download](https://data.mendeley.com/public-api/zip/27x8mjm8k4/download/1) or choose **Download All** on the source page. The following commands run from the project root and leave the archive and original CSVs in a new temporary directory.

```sh
data_dir=$(mktemp -d)
curl --fail --location --max-filesize 15000000 \
  'https://data.mendeley.com/public-api/zip/27x8mjm8k4/download/1' \
  --output "$data_dir/retail.zip"
unzip -j "$data_dir/retail.zip" 'Retail Transactions and Stocks Data/retail_*_ml_apl.csv' -d "$data_dir"
.venv/bin/python scripts/prepare_retail.py "$data_dir" --check
.venv/bin/python scripts/prepare_retail.py "$data_dir" --output-dir "$data_dir"
```

[The adapter](../scripts/prepare_retail.py) checks both original hashes against the [publisher's file metadata](https://data.mendeley.com/public-api/datasets/27x8mjm8k4/files?folder_id=root&version=1), then independently regenerates and checks the extracts. A missing or changed source fails verification. The script refuses to overwrite a different existing file.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| retail_sales_ml_apl.csv | 39,072,489 | `da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1` |
| retail_inventory_ml_apl.csv | 99,994,250 | `c765678a26c2d024e8300b8f5b4a67cb2e2bde6e24213f202914557d000ce37d` |
| retail.csv | 57,155 | `a66245892255ecabd8174d4672e1d8b7697976e22cb65d458d6d3b6b3e80476a` |
| opening_stock.csv | 2,809 | `26da0e0da296697ad8524078f610c4088f1228c47be20f1089cb81ac459bbf03` |
