# Production history from a bottling line

The [bundled CSV](../src/factory_twin/fixtures/production.csv) contains **59 observed production windows over 56 dates** from July 22, 2022 through February 10, 2023. It describes one beverage filling line and two container sizes. It supplies empirical elapsed time per unit for a planning assumption. It contains no customer orders, shipment records, freight rates or individual unit timestamps.

## Credit and reuse

Adapted from Gabriel Augusto David, Paulo Monteiro de Carvalho Monson and Cristiano Soares Junior (January 4, 2026), [Industrial Production Time-Series Dataset from a Beverage Bottling Line, version 1.0](https://doi.org/10.5281/zenodo.18146866), Zenodo. The authors describe real industrial monitoring. The [repository record](https://zenodo.org/records/18146866) lists [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The extract retains this license. Keep attribution, source and license links, and the description of changes with redistributed data. No endorsement is implied.

## Reproduce the extract

The application reads the included CSV offline. To reproduce it from the [source workbook](https://zenodo.org/api/records/18146866/files/production_raw.xlsx/content), run from the project root.

```bash
mkdir -p dist/sources
curl --fail --location --proto '=https' --max-filesize 128423 \
  https://zenodo.org/api/records/18146866/files/production_raw.xlsx/content \
  --output dist/sources/production_raw.xlsx
.venv/bin/python scripts/prepare_production.py dist/sources/production_raw.xlsx --check
.venv/bin/python -m pytest -q tests/test_production_source.py
```

The [adapter](../scripts/prepare_production.py) checks the source size and SHA-256 before parsing workbook XML. It never evaluates formulas, follows workbook connections or imports private workbook metadata. The check compares CSV bytes, including UTF-8 encoding, header, LF endings and source order. Replace `--check` with `--output dist/sources/production.csv` to write a separate copy.

| File | Identifier |
|---|---|
| Zenodo record | `10.5281/zenodo.18146866` |
| Workbook size | 128,423 bytes |
| Workbook MD5 from Zenodo | `d9c095d5eba8706ac7dda92af63f5c35` |
| Workbook SHA-256 | `0b1680dc522a74eb2f88e3e9881be44432eb73de2cd555084f5a8243923a359c` |
| CSV SHA-256 | `6df9a8883e99e4513e314eb7c02d84aae0107d62b28d7f3bfeba82d7429355a7` |

### Changes to the data

Use rows 2–60 of `daily_operation_summary`. Keep separate product windows on the same day. Omit efficiency and operating-rate calculations, hourly summaries, and downtime records.

| CSV field | Derivation |
|---|---|
| `batch_id` | `Z18146866-R` plus workbook row number. This identifies a window. The plant's batch IDs are unknown. |
| `sku` | `product_type_l` plus L. Container size is a grouping proxy. |
| `station` | “Bottling”, a label for the single recorded line. |
| `start`, `end` | Excel `date` plus `production_start_time` or `production_end_time`. Round each clock once to the nearest second, ties to even. Preserve the unzoned wall clock. |
| `quantity` | `production_units` in containers. All 59 counts times size reconcile to `liters_produced`. |

For every row, the source endpoints agree with `monitored_time_dec` to within a second. In 16 rows, `operation_time_dec` plus `pause_time_dec` differs from monitored hours by more than one second. The adapter lists those rows. This analysis uses only observed endpoints and counts for pace. A run includes any setup, pauses and other losses inside its recorded interval. Adding those losses again as planned downtime can overstate lead time.

## Import and interpretation

Provide one completed window per batch, SKU and station. Use the six column names above. Use distinct batch IDs for repeated visits or rework. The [analyzer](../src/factory_twin/production_history.py) accepts up to 25,000 records. It trims surrounding spaces, keeps case and requires printable identifiers starting with a letter or digit, up to 100 characters. Unit counts must be whole numbers from 1 through 1,000,000,000.

Use ISO timestamps to seconds, such as `2023-02-11T00:00:00` for the bundled example's cutoff. Use UTC offsets throughout, including the cutoff, or use one unzoned clock throughout. Offset-aware readings convert to UTC. The source does not identify a time zone. Unzoned clocks cannot resolve daylight-saving changes.

Rows with a missing or extra field, invalid amount, malformed time, nonpositive duration or finish after the cutoff are excluded. Ending exactly at the cutoff counts. Among eligible rows with the same batch, SKU and station, exact repeats count once. Conflicting records are all excluded. The exception list gives the original CSV record number, starting at two, field and reason. A batch that visits multiple stations contributes once per visit to the relevant groups. Summing quantities across stations would double-count output.

For each window divide elapsed seconds by completed units. For example, workbook row 2 spans 11:58:04–20:46:55 on July 22, 2022. The 31,731 seconds divided by 2,849 containers give 11.14 seconds per unit. Each window has one vote in the median and 90th percentile. P90 uses linear interpolation at index `0.9 × (n − 1)` in sorted, zero-based order. Larger seconds per unit mean slower production. P90 is an observed percentile, with no promised service level.

### Check the estimate on later production

At five or more observations per station and SKU, reserve the latest 20% by start time, rounded up. Tied starts stay together. Earlier windows still open at the first test start remain in descriptive statistics but cannot train the estimate. Fit a separate median seconds per unit using only earlier completed windows. Multiply by each later window’s actual quantity. The signed error is estimated minus recorded lot duration. A positive bias means the estimated run lasted too long. Without earlier or later samples, errors are unavailable.

Results below use `2023-02-11T00:00:00`. Full-history rates include later windows. The error check uses only training rates to estimate later durations.

| Size | Windows | Units | P50 s/unit | P90 s/unit | Median window min | Training windows | Test windows | Training s/unit | Mean absolute error min/window | Bias min/window |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 L | 39 | 46,041 | 11.87 | 19.26 | 270.0 | 31 | 8 | 13.51 | 83.1 | +83.0 |
| 5 L | 20 | 14,847 | 16.97 | 25.58 | 197.5 | 16 | 4 | 19.07 | 40.9 | +40.9 |

The held-out errors are large enough to affect pickup decisions. These checks condition on observed output and cover few later windows. They cannot establish future quantity, parallel server count, operator speed, release timing, causal effects of extra equipment or shipping accuracy. Review process and volume compatibility before carrying any rate into a new scenario.
