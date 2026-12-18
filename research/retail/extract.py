"""Build the Feb–Mar 2026 retail panel from the pinned Mendeley V1 sales CSV."""

import argparse
import csv
import hashlib
import io
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL_SIZE = 39_072_489
ORIGINAL_SHA256 = "da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1"
EXPECTED = {
    "panel.csv": "c4c2809110d2ca689f0de1dfd24a5560afa481d8579be6d3d7979012744b4a74",
    "coverage.csv": "6baedcfa71ee4925f6db115a5a33651804a71dc93d956beaee5a0bd72f2d8a22",
}
DAYS = [(date(2026, 2, 1) + timedelta(days=n)).isoformat() for n in range(56)]
TRAIN = set(DAYS[:28])
TEST = set(DAYS[28:])


def encode(header, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def extract(rows):
    daily, activity, source, rank = Counter(), Counter(), Counter(), Counter()
    training_stores = set()
    for row in rows:
        day = row["Transaction Date"]
        if day not in TRAIN and day not in TEST:
            continue
        store, sku = row["Store"], row["Product No"]
        source[day, store] += 1
        if row["Is Return"] == "1":
            continue
        qty = Decimal(row["Qty Sold"])
        if row["Is Return"] != "0" or not qty.is_finite() or qty < 0 or int(qty) != qty:
            raise ValueError(f"Unexpected sales quantity or return indicator on {day}.")
        if not qty:
            continue
        quantity = int(qty)
        daily[day, store, sku] += quantity
        activity[day, store] += quantity
        # Freeze the outlet universe and selection using training observations only.
        if day in TRAIN:
            rank[sku] += quantity
            training_stores.add(store)

    stores = sorted(training_stores)
    skus = sorted(rank, key=lambda sku: (-rank[sku], sku))[:10]
    if len(stores) != 40 or len(skus) != 10:
        raise ValueError("Expected 40 stores and 10 training-selected SKUs.")
    if any(store not in training_stores for _, store in source):
        raise ValueError("Unexpected additional store in holdout.")
    return {
        "panel.csv": encode(
            ("date", "store", "sku", "units"),
            ((*key, daily[key]) for key in product(DAYS, stores, sorted(skus))),
        ),
        "coverage.csv": encode(
            ("date", "store", "active", "all_item_units", "source_rows"),
            (
                (*key, int(activity[key] > 0), activity[key], source[key])
                for key in product(DAYS, stores)
            ),
        ),
    }


def rebuild(path):
    with path.open("rb") as stream:
        if (
            path.stat().st_size != ORIGINAL_SIZE
            or hashlib.file_digest(stream, "sha256").hexdigest() != ORIGINAL_SHA256
        ):
            raise ValueError("Expected retail_sales_ml_apl.csv from Mendeley V1.")
        stream.seek(0)
        with io.TextIOWrapper(stream, encoding="utf-8", newline="") as text:
            return extract(csv.DictReader(text, strict=True))


def describe(outputs):
    panel = list(csv.DictReader(io.StringIO(outputs["panel.csv"].decode())))
    coverage = list(csv.DictReader(io.StringIO(outputs["coverage.csv"].decode())))
    for name, dates in (("Selection", TRAIN), ("Holdout", TEST)):
        rows = [r for r in panel if r["date"] in dates]
        days = [r for r in coverage if r["date"] in dates]
        print(
            f"{name} {min(dates)} to {max(dates)} | {len(rows):,} rows | "
            f"{sum(int(r['units']) for r in rows):,} selected units | "
            f"{sum(int(r['all_item_units']) for r in days):,} all-item units | "
            f"{sum(int(r['active']) for r in days):,}/{len(days):,} active store-days"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", help="Original retail_sales_ml_apl.csv")
    parser.add_argument("--check", action="store_true", help="Verify without writing")
    parser.add_argument("--output-dir", type=Path, default=HERE)
    args = parser.parse_args()
    if args.source is None and not args.check:
        parser.error("Provide the original sales CSV or use --check to verify local extracts.")
    try:
        targets = {name: args.output_dir / name for name in EXPECTED}
        if args.source is None:
            outputs = {name: path.read_bytes() for name, path in targets.items()}
        else:
            outputs = rebuild(args.source)
        for name, path in targets.items():
            digest = hashlib.sha256(outputs[name]).hexdigest()
            print(f"{name} SHA-256 {digest}")
            if digest != EXPECTED[name]:
                raise ValueError(f"{name} does not match the pinned SHA-256.")
            if (args.check or path.exists()) and path.read_bytes() != outputs[name]:
                raise ValueError(f"{path} differs from the verified extract.")
        if not args.check:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            for name, path in targets.items():
                if not path.exists():
                    with path.open("xb") as target:
                        target.write(outputs[name])
        describe(outputs)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
