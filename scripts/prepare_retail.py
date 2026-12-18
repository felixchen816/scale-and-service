"""Rebuild the CC BY 4.0 retail excerpt. See docs/retail-source.md for provenance."""

import argparse
import csv
import hashlib
import io
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "src/factory_twin/fixtures/retail.csv"
SOURCE_SIZE = 39_072_489
SOURCE_SHA256 = "da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1"
PANEL_SHA256 = "a66245892255ecabd8174d4672e1d8b7697976e22cb65d458d6d3b6b3e80476a"
STOCK_FIXTURE = FIXTURE.with_name("opening_stock.csv")
STOCK_SIZE = 99_994_250
STOCK_SOURCE_SHA256 = "c765678a26c2d024e8300b8f5b4a67cb2e2bde6e24213f202914557d000ce37d"
STOCK_SHA256 = "26da0e0da296697ad8524078f610c4088f1228c47be20f1089cb81ac459bbf03"
STOCK_DATE = "2025-12-10"
DAYS = [(date(2025, 12, 11) + timedelta(days=i)).isoformat() for i in range(14)]


def panel(rows):
    """Count recorded sales only. Never convert a missing store-day feed to zero."""
    units = Counter()
    by_product = Counter()
    active = set()
    stores = set()
    for row in rows:
        day, store, sku = row["Transaction Date"], row["Store"], row["Product No"]
        stores.add(store)
        if not DAYS[0] <= day <= DAYS[-1] or row["Is Return"] == "1":
            continue
        qty = Decimal(row["Qty Sold"])
        if row["Is Return"] != "0" or qty < 0 or qty != qty.to_integral_value():
            raise ValueError("Expected whole nonnegative sales units and known return flags.")
        if qty:
            active.add((day, store))
            units[day, store, sku] += int(qty)
            by_product[sku] += int(qty)

    if len(stores) != 40 or active != set(product(DAYS, stores)):
        raise ValueError("Missing daily sales coverage for one or more of the 40 stores.")
    skus = sorted(by_product, key=lambda sku: (-by_product[sku], sku))[:3]
    if len(skus) != 3 or {(s, p) for _, s, p in units if p in skus} != set(product(stores, skus)):
        raise ValueError("The top three items must each have sales at all 40 stores.")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["date", "store", "sku", "demand"])
    for key in product(DAYS, sorted(stores), sorted(skus)):
        writer.writerow([*key, units[key]])
    return output.getvalue().encode("utf-8")


def _source(path, size, digest):
    with path.open("rb") as stream:
        if (
            path.stat().st_size != size
            or hashlib.file_digest(stream, "sha256").hexdigest() != digest
        ):
            raise ValueError(f"Expected {path.name} from Mendeley V1. SHA-256 mismatch.")
        stream.seek(0)
        with io.TextIOWrapper(stream, encoding="utf-8", newline="") as text:
            yield from csv.DictReader(text, strict=True)


def prepare(path):
    return panel(_source(path, SOURCE_SIZE, SOURCE_SHA256))


def opening_stock(rows, sales):
    """Use one recorded on-hand interval covering December 10 per store and item."""
    pairs = {(r["store"], r["sku"]) for r in csv.DictReader(io.StringIO(sales.decode("utf-8")))}
    found = {}
    for row in rows:
        key = row["Store"], row["Product No"]
        if key not in pairs or not row["Start Date"] <= STOCK_DATE <= row["End Date"]:
            continue
        if key in found or not row["Qty on hand"].isdecimal():
            raise ValueError("Expected one nonnegative whole-unit observation for each item.")
        found[key] = int(row["Qty on hand"])
    if found.keys() != pairs:
        raise ValueError("Missing prior-day inventory. Do not infer zero stock from a gap.")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["store", "sku", "on_hand"])
    for key in sorted(found):
        writer.writerow([*key, found[key]])
    return output.getvalue().encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", help="Directory with both original CSVs")
    parser.add_argument("--output-dir", type=Path, default=FIXTURE.parent)
    parser.add_argument("--check", action="store_true", help="Verify without writing")
    args = parser.parse_args()
    if args.source is None and not args.check:
        parser.error("Provide the original CSV directory, or use --check to verify bundled copies.")
    try:
        sales_path = args.output_dir / FIXTURE.name
        stock_path = args.output_dir / STOCK_FIXTURE.name
        if args.source:
            sales = prepare(args.source / "retail_sales_ml_apl.csv")
            rows = _source(
                args.source / "retail_inventory_ml_apl.csv", STOCK_SIZE, STOCK_SOURCE_SHA256
            )
            stock = opening_stock(rows, sales)
        else:
            sales, stock = sales_path.read_bytes(), stock_path.read_bytes()
        files = [(sales_path, sales, PANEL_SHA256), (stock_path, stock, STOCK_SHA256)]
        for path, data, digest in files:
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"{path.name} SHA-256 mismatch.")
            if (args.check or path.exists()) and path.read_bytes() != data:
                raise ValueError(f"{path} differs from the verified extract. Choose a new path.")
        if not args.check:
            for path, data, _ in files:
                if not path.exists():
                    with path.open("xb") as target:
                        target.write(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("Adapted from Jimmy Smith (2026), Retail Transactions and Stocks Data V1, CC BY 4.0.")
    print("Verified 40 stores × 3 items × 14 days. 833 sold excluding returns, 956 on hand Dec 10.")
    for path, _, digest in files:
        print(f"{path.name} SHA-256 {digest}")


if __name__ == "__main__":
    main()
