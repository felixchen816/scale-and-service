# Delivery history and source

Doby. 2023. *Supply Chain Shipment Pricing Dataset*. USAID Development Data Library, [a3rc-nmf6](https://data.usaid.gov/d/a3rc-nmf6). Published by USAID, Bureau for Global Health. The SCMS records cover health commodities supplied through PEPFAR. The year in the citation comes from the publisher. These transactions occurred much earlier.

The bundled [UTF-8 CSV](../src/factory_twin/fixtures/deliveries.csv) is the original, unchanged USAID export [archived on December 17, 2024](https://web.archive.org/web/20241217023901id_/https://data.usaid.gov/api/views/a3rc-nmf6/rows.csv?accessType=DOWNLOAD). It has 33 columns and 10,324 line items. The [archived USAID data dictionary](https://web.archive.org/web/20241217023901id_/https://data.usaid.gov/api/views/a3rc-nmf6) identifies the author, meanings, preferred citation and license. Its license field specifies [Creative Commons Attribution-NoDerivatives 4.0 International](https://creativecommons.org/licenses/by-nd/4.0/). Follow that specific license even though the general access comment mentions CC BY. Retain the attribution, source and license when sharing the original. The license forbids distribution of adapted material and [disclaims warranties](https://creativecommons.org/licenses/by-nd/4.0/legalcode.en). Calculations here are independent analysis. No endorsement is implied. Review permissions before sharing a transformed dataset.

## Reproduce the input

Run the offline check locally to verify all bytes, unique source item IDs, shipment IDs and one designated first line per shipment.

```sh
.venv/bin/python scripts/prepare_deliveries.py --check
```

To independently acquire the same source, use an empty directory for the download. The script refuses changed bytes, including a different row order or an archive error page. It never replaces a different existing file.

```sh
curl --fail --location --max-filesize 3820996 \
  'https://web.archive.org/web/20241217023901id_/https://data.usaid.gov/api/views/a3rc-nmf6/rows.csv?accessType=DOWNLOAD' \
  --output scms.csv
.venv/bin/python scripts/prepare_deliveries.py scms.csv --check
.venv/bin/python scripts/prepare_deliveries.py scms.csv --output verified.csv
```

Expected size is 3,820,996 bytes. SHA-256 is `c9ca9530539e7dbf37b377f3fcd383e1faa81c8e41c707e280b20a485508a537`. The live host was unavailable during verification. The local app works offline. A separate [public copy](https://github.com/aarshg28/Supply-Chain-Analysis/blob/main/SCMS_Delivery_History_Dataset_20150929.csv) matched the six mapped fields across all IDs after aligning item IDs, header case and blank modes marked N/A. Only the archived USAID export is bundled.

## Use one shipment per observation

| Mapped key | Source column | Interpretation |
| --- | --- | --- |
| `id` | `asn/dn #` | One advanced shipment note or delivery note. Source `id` identifies an item row. |
| `lane` | `country` | Destination country only. Origin and routing are unavailable. |
| `service` | `shipment mode` | Broad mode. Blank for 226 shipment IDs. |
| `promise` | `scheduled delivery date` | Current anticipated date, potentially revised. |
| `delivered` | `delivered to client date` | Actual delivery event. The separate recording date describes data entry. |
| `freight` | `freight cost (usd)` | USD shipment total, reported once where available. Line-item quantities represent packs and do not weight shipments. |

Dates have calendar-day precision with no time zone. The replay cutoff uses the end of the selected day. Use ISO dates from 1900-01-01 through 2099-12-31. Row dates also accept U.S. `M/D/YYYY` or English `D-Mon-YY` and `D-Mon-YYYY`, with two-digit years interpreted as 2000–2099. Delivery dates span May 2, 2006 through September 14, 2015. Scheduled dates extend through December 31, 2015.

- Repeated IDs collapse before counting. Missing IDs are exceptions outside the shipment denominator. Missing schedules, invalid dates and disagreements among lines on schedule, observable delivery, mode or destination exclude the shipment. A consistently missing mode or destination stays in an unknown group.
- Only shipments due and delivered by the cutoff count toward the late fraction. Delivery on the scheduled day qualifies as on time. Unobserved deliveries and future schedules stay pending. Pending shipments due by the end of that day are flagged overdue. Later actual dates are hidden before checking agreement. Only eligible IDs contribute freight.
- A single unambiguous shipment amount counts once in integer cents. Identical values repeated across lines count once. Same-ID SCMS references point to another item on the shipment. Blank, included, separately invoiced, malformed or conflicting charges remain unknown when no unambiguous total exists. For other files, map shipment totals only. Skip item-level charges.
- Coverage divides eligible IDs by all identified shipments, including excluded and pending cases. Monthly groups use the scheduled month and only schedules through the selected day. No scheduled month is assigned where schedules disagree. An empty denominator has an unknown rate. Exception row numbers point to the first line of the affected shipment, counting the header as row one. Warnings can concern price coverage or missing mode even for a usable delivery.

## Audit checks

At December 31, 2015 the 10,324 lines resolve to 7,030 shipments. Ten conflicting schedules leave 7,020 eligible, of which 798 arrived after schedule (11.37%). The 6,191 eligible IDs with known freight total $68,765,127.67. For example, DN-1580 has two items bound for Mozambique by air. It arrived on January 26, 2010 against January 19, seven days late. The recorded $1,816.73 counts once. ASN-19166 contains 54 lines with two distinct schedules and is excluded.

At May 15, 2014 there are 5,863 eligible IDs and 623 late deliveries. Of the 1,157 pending, 11 are overdue. These cuts use the same retrospective file. Schedules might have changed and the file lacks reliable information about when every field first became known. The replay cannot reconstruct the live planning queue. Completed cases can understate delays, especially near the cutoff.

Use the fractions to identify cohorts for review. They do not establish predicted risk, the effect of switching modes, a freight quote, total landed cost or product-specific lead time. USAID [warns against specific country or product cost and lead-time inferences](https://data.amerigeoss.org/dataset/supply-chain-shipment-pricing-data). The factory records belong to a different source. No shipment is linked to a factory batch.
