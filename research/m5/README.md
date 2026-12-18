# Historical Walmart sales from M5

This adapter rebuilds the M5 competition's 70 daily store-by-department sales series from the item data. The [study design](design.md) defines how those observations enter the service experiment. The repository includes the adapter and fingerprints. Keep the downloaded files and derived panel outside the repository.

## Provenance

Walmart provided the historical US unit sales for the M5 competition. The [organizers' repository](https://github.com/Mcompetitions/M5-methods) links to the [public competition release](https://drive.google.com/drive/folders/1D6EWdVSaOtrP1LEFh1REjI3vej6iUS_4?usp=sharing) under **Dataset**. The [Nixtla archive](https://github.com/Nixtla/m5-forecasts) packages that same release as a ZIP. The two uncompressed files used here match the SHA-256 values recorded independently for the organizer files by [skforecast](https://github.com/skforecast/skforecast-datasets/blob/main/scripts/build_m5_daily.py). No Kaggle account or competition submission is needed.

See Makridakis, Spiliotis and Assimakopoulos (2022), [The M5 competition: Background, organization, and implementation](https://www.sciencedirect.com/science/article/pii/S0169207021001187), for the sampling and hierarchy, and [M5 accuracy competition: Results, findings, and conclusions](https://www.sciencedirect.com/science/article/pii/S0169207021001874) for the competition results. Store by department is level 9 of the M5 hierarchy.

## Local reproduction

From the repository root, use Python 3.11 or later with its standard library. The download is 50,219,189 bytes. The adapter opens only the calendar and training sales members. It never unpacks the archive to the repository.

```sh
data_dir=$(mktemp -d)
curl --fail --location --max-filesize 51000000 \
  https://raw.githubusercontent.com/Nixtla/m5-forecasts/main/datasets/m5.zip \
  --output "$data_dir/m5.zip"
python3 research/m5/extract.py "$data_dir/m5.zip" --output "$data_dir/panel.csv"
python3 research/m5/extract.py "$data_dir/m5.zip" --check "$data_dir/panel.csv"
```

A directory containing the two original CSVs can replace the ZIP path. The adapter validates the exact uncompressed source bytes in both modes. Use a new destination outside the repository for each build. To check a previously built panel offline without access to the archive, run the following command.

```sh
python3 research/m5/extract.py --check "$data_dir/panel.csv"
```

Every verification checks the panel fingerprint, grid, integer units and independent day totals for January 29, 2011, April 25, 2016 and May 22, 2016. Giving `--check` the source as well runs a second calculation. The builder adds each item's daily vector into the corresponding department. The independent pass groups the original records, transposes the item rows and sums each date column, then compares every store-department-day with the saved panel.

## What is in the panel

- The source contains 3,049 distinct item IDs at each of ten anonymized stores in California (4), Texas (3) and Wisconsin (3). The adapter checks for duplicate store-item pairs, matching item sets, consistent hierarchy labels and nonnegative integer unit counts. All 30,490 series and 59,181,090 daily observations enter the sums.
- The release's calendar has 1,969 rows in date order. The adapter verifies the uninterrupted sequence from January 29, 2011 through June 19, 2016. The training sales file contains five hierarchy fields followed by `d_1` through `d_1941`. Column `d_n` maps to the nth calendar row after its header. The panel ends on May 22, 2016. The competition's last 28 test days are excluded.
- For each date and store, sum all items separately in `FOODS_1` (216 items), `FOODS_2` (398), `FOODS_3` (823), `HOBBIES_1` (416), `HOBBIES_2` (149), `HOUSEHOLD_1` (532) and `HOUSEHOLD_2` (515). Include every zero. The result is a UTF-8 CSV with LF endings and columns `date,store,dept,units`, sorted by ISO date, store ID and department ID.
- The full grid contains 135,870 rows, 66,927,173 units and 363 zero-unit rows. Dates, stores and departments are retained regardless of recorded sales volume.

| Panel days | Calendar dates, inclusive | Study use |
| --- | --- | --- |
| 1–9 | Jan 29 – Feb 6, 2011 | Retained for reproducibility, outside the aligned blocks |
| 10–1,913 | Feb 7, 2011 – Apr 24, 2016 | 68 consecutive four-week blocks |
| 1,914–1,941 | Apr 25 – May 22, 2016 | Separate four-week check, originally the M5 validation period |

## Fingerprints

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `sales_train_evaluation.csv` | 121,168,898 | `c21a519596680feb86f27a9e62f6c8b583f8be60c2c195f080ae8ca2990af2b7` |
| `calendar.csv` | 112,477 | `568d0fe5f41790142379698732908e4e57432c1c6396f3f59fb880a9c2b54231` |
| `panel.csv` | 4,027,754 | `c28041a47697d21beb9177e7aa8a946d19ec7c402e63ff71a3480a0590f96b4b` |

## Interpretation

These are historical recorded sales for the selected items and stores. A zero may reflect no purchases, a closure, lack of stock or an item outside its selling period. Sales alone cannot distinguish these causes or measure unfilled demand. Units count products of different sizes. Treating them as interchangeable processing slots is a modeling assumption. This sample provides no direct evidence of Walmart's actual allocations, deliveries, costs, promised service or current nationwide operations.
