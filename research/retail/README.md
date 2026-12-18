# Fixed-cohort retail sales panel

Adapted from Jimmy Smith (2026), [Retail Transactions and Stocks Data, version 1](https://data.mendeley.com/datasets/27x8mjm8k4/1), Mendeley Data, published April 27, 2026, [DOI 10.17632/27x8mjm8k4.1](https://doi.org/10.17632/27x8mjm8k4.1). Source and these extracts use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep the author, source link, license and description of changes with copies. No endorsement is implied.

The publisher describes a stratified sample of 40 stores and 2,326 SKUs from an unnamed retailer. The ten selected SKUs are footwear products. This sample supports a test of sales forecasting on intermittent series. It cannot identify any named chain's operating performance.

## Construction and time split

1. Use the sales CSV from version 1. Keep February 1 through March 28, 2026, inclusive, in the source's calendar dates. Both windows run Sunday through Saturday for four weeks. These dates were fixed before measuring the selected items' holdout sales. No alternative period was substituted for higher data coverage.
2. Sum whole `Qty Sold` values with `Is Return = 0` across sales channels for each `Transaction Date`, `Store` and `Product No`. Do not multiply by `Number of Transactions`. Exclude return rows. Use the product number field because codes in description text may differ.
3. Freeze the 40 stores with at least one gross sale during February. Rank products across those stores by total gross February units descending, then by ascending product code to break ties. Retain the first ten. The 10th and 11th products sold 79 and 77 units respectively. Neither the store list nor the product ranking uses March sales.
4. [panel.csv](panel.csv) has one row per date, store and selected SKU, sorted by these three keys, with integer `units`. Complete the grid with zeros for absent sales. Each row represents **recorded gross sales**. Zero may reflect a lack of transactions, a product unavailable for sale, a closed store or a reporting gap. Inventory, procurement, price, margin and lost sales are outside this extract.
5. [coverage.csv](coverage.csv) contains one row per date and store. `source_rows` counts all original rows, including returns. `all_item_units` sums nonreturn units across every SKU in the sample. `active` equals 1 if that sum is positive, otherwise 0. Use these flags to audit data availability or to score a secondary subset. They belong to the same day as the outcome, so using future flags to generate predictions would leak information.

| Measure | Selection, Feb 1–28 | Holdout, Mar 1–28 |
| --- | ---: | ---: |
| Days | 28 | 28 |
| Store-days | 1,120 | 1,120 |
| Store-days with positive gross sales of any item | 1,071 | 1,102 |
| Store-days with rows but no positive gross sale | 2 | 3 |
| Store-days with no source rows | 47 | 15 |
| Units across all products | 10,899 | 11,807 |
| Selected store-SKU-days | 11,200 | 11,200 |
| Positive selected store-SKU-days | 817 | 553 |
| Zero selected store-SKU-days | 10,383 | 10,647 |
| Distinct selected store-SKU pairs with a sale | 351 | 213 |
| Selected units | 1,106 | 612 |

A positive all-item sale offers some evidence of store activity. It cannot prove that the entire feed or any individual item's availability was complete. No consecutive 56-day window in the source contained positive sales at all 40 stores every day. Retaining the scheduled dates avoids optimizing the split against holdout coverage. The earlier [December replay](../../docs/retail-source.md) used different dates and an in-period selection rule.

## Selected products

| February rank | Product | February gross units | March 1–28 gross units |
| ---: | --- | ---: | ---: |
| 1 | PROD-183476 | 171 | 13 |
| 2 | PROD-183475 | 162 | 36 |
| 3 | PROD-100805 | 141 | 194 |
| 4 | PROD-183473 | 105 | 34 |
| 5 | PROD-100804 | 98 | 137 |
| 6 | PROD-100803 | 91 | 126 |
| 7 | PROD-184561 | 91 | 15 |
| 8 | PROD-184562 | 88 | 14 |
| 9 | PROD-183474 | 80 | 24 |
| 10 | PROD-181849 | 79 | 19 |

The all-item total grew while the selected cohort shrank. Selecting February bestsellers intentionally concentrates on high recent volumes, which can later revert toward typical levels. Product life cycles, availability and promotion timing are possible explanations for shifts. These files alone cannot identify causes or measure unconstrained demand.

## Reproduction

[extract.py](extract.py) uses the Python 3.11+ standard library. Run from the repository root. This offline command checks the exact two bundled files and summarizes the time split.

```sh
python3 research/retail/extract.py --check
```

For an independent rebuild, use the [public version 1 ZIP](https://data.mendeley.com/public-api/zip/27x8mjm8k4/download/1) or choose **Download All** on the source page. The following commands leave the download and rebuilt CSVs in a new temporary directory.

```sh
data_dir=$(mktemp -d)
curl --fail --location --max-filesize 15000000 \
  'https://data.mendeley.com/public-api/zip/27x8mjm8k4/download/1' \
  --output "$data_dir/retail.zip"
unzip -j "$data_dir/retail.zip" 'Retail Transactions and Stocks Data/retail_sales_ml_apl.csv' -d "$data_dir"
python3 research/retail/extract.py "$data_dir/retail_sales_ml_apl.csv" --check
python3 research/retail/extract.py "$data_dir/retail_sales_ml_apl.csv" --output-dir "$data_dir/rebuilt"
```

The source argument triggers a full rebuild from the hash-checked original CSV. With `--check`, the script compares both results byte for byte with the bundled extracts. A different existing output is never overwritten. Both extracts use UTF-8 and LF line endings. Only the derived CSVs are bundled here.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| retail_sales_ml_apl.csv | 39,072,489 | `da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1` |
| panel.csv | 761,621 | `c4c2809110d2ca689f0de1dfd24a5560afa481d8579be6d3d7979012744b4a74` |
| coverage.csv | 60,121 | `6baedcfa71ee4925f6db115a5a33651804a71dc93d956beaee5a0bd72f2d8a22` |
