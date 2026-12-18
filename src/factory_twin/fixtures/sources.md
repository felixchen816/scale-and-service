# Bundled example data

## deliveries.csv

Doby. 2023. *Supply Chain Shipment Pricing Dataset*. USAID Development Data Library, [a3rc-nmf6](https://data.usaid.gov/d/a3rc-nmf6). [Unchanged USAID CSV](https://web.archive.org/web/20241217023901id_/https://data.usaid.gov/api/views/a3rc-nmf6/rows.csv?accessType=DOWNLOAD) from December 17, 2024. The [archived metadata](https://web.archive.org/web/20241217023901id_/https://data.usaid.gov/api/views/a3rc-nmf6) identifies the author, data definitions and [CC BY-ND 4.0 license](https://creativecommons.org/licenses/by-nd/4.0/). Keep attribution and license with the unmodified file. The license prohibits sharing adapted material and [disclaims warranties](https://creativecommons.org/licenses/by-nd/4.0/legalcode.en). Data cover 10,324 historical health commodity line items across 7,030 shipment IDs. The recorded schedule can have been revised. These figures cannot establish current service performance, specific transportation costs or product lead times.

SHA-256 `c9ca9530539e7dbf37b377f3fcd383e1faa81c8e41c707e280b20a485508a537`

## production.csv

Adapted from Gabriel Augusto David, Paulo Monteiro de Carvalho Monson and Cristiano Soares Junior (2026), [Industrial Production Time-Series Dataset from a Beverage Bottling Line, version 1.0](https://doi.org/10.5281/zenodo.18146866), Zenodo, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This extract preserves the license. The six-column extract uses 59 windows from the daily summary, creates IDs from source row numbers, labels one station and two container sizes, rounds unzoned timestamps to seconds, preserves unit counts and omits unrelated columns and sheets. Elapsed times include stops. No relationship to the shipment dataset or endorsement by any source is implied.

SHA-256 `6df9a8883e99e4513e314eb7c02d84aae0107d62b28d7f3bfeba82d7429355a7`

## Planning examples

- `dispatch.json` contains illustrative work orders, shipment terms and operating assumptions. The application adds observed median elapsed seconds per unit from `production.csv` at runtime. Plant identity, carrier commitments and real order outcomes cannot be inferred.
- `teaching.json` and `shift.json` are invented training scenarios with simulated rates.
- `factory.json` is the package copy of the project's original synthetic `examples/multi_stage_scenarios.json`. It explores demand and production differences.

## retail.csv and opening_stock.csv

Adapted from Jimmy Smith (2026), [Retail Transactions and Stocks Data, version 1](https://doi.org/10.17632/27x8mjm8k4.1), Mendeley Data, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). These extracts retain that license. Keep this credit and the license with copies. No endorsement is implied.

The extracts retain store and item codes for 40 storefronts and three footwear SKUs selected by gross sales over December 11–24, 2025. Daily quantities exclude returns. Zero denotes no recorded sale and may reflect unavailable stock. The opening balances use on-hand records covering December 10, with inclusive interval endpoints. The source gives no clock time or zone. Using those quantities to open December 11 is an assumption. Prices and unrelated columns are omitted. Any modeled supply network, costs and additional stores are assumptions. The retailer is unnamed.

- `retail.csv` SHA-256 `a66245892255ecabd8174d4672e1d8b7697976e22cb65d458d6d3b6b3e80476a`
- `opening_stock.csv` SHA-256 `26da0e0da296697ad8524078f610c4088f1228c47be20f1089cb81ac459bbf03`

## companies.csv

The annual panel transcribes 18 company-years of selected financial statement items and store counts from issuer filings. Each row gives its own source URL, page or note locator, fiscal year end, currency and reporting scope. The amounts are in millions of local currency. RMB thousands are divided by 1,000. These records are descriptive comparisons and are independent of simulated rates, capacities and dispatch rules.
