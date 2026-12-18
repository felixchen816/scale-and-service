"""Reproduce the 70 Walmart M5 store-department series locally, using only stdlib."""

import argparse
import csv
import hashlib
import io
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import date, timedelta
from itertools import groupby, islice, product
from operator import add, itemgetter
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
START = date(2011, 1, 29)
DAYS = 1941
STORES = ["CA_1", "CA_2", "CA_3", "CA_4", "TX_1", "TX_2", "TX_3", "WI_1", "WI_2", "WI_3"]
DEPTS = {
    "FOODS_1": 216,
    "FOODS_2": 398,
    "FOODS_3": 823,
    "HOBBIES_1": 416,
    "HOBBIES_2": 149,
    "HOUSEHOLD_1": 532,
    "HOUSEHOLD_2": 515,
}
DATES = [(START + timedelta(days=n)).isoformat() for n in range(1969)]
SALES = "sales_train_evaluation.csv"
CALENDAR = "calendar.csv"
FILES = {
    SALES: (121_168_898, "c21a519596680feb86f27a9e62f6c8b583f8be60c2c195f080ae8ca2990af2b7"),
    CALENDAR: (112_477, "568d0fe5f41790142379698732908e4e57432c1c6396f3f59fb880a9c2b54231"),
}
PANEL_SHA256 = "c28041a47697d21beb9177e7aa8a946d19ec7c402e63ff71a3480a0590f96b4b"
COLUMNS = ["date", "store", "dept", "units"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def source_csv(source, name):
    """Read only the chosen member. Pin uncompressed bytes independently of ZIP metadata."""
    size, expected = FILES[name]
    with ExitStack() as stack:
        if source.is_dir():
            path = source / name
            require(path.stat().st_size == size, f"Unexpected size of {name}")
            file = stack.enter_context(path.open("rb"))
        else:
            archive = stack.enter_context(ZipFile(source))
            require(archive.namelist().count(name) == 1, f"Expected exactly one {name}")
            require(archive.getinfo(name).file_size == size, f"Unexpected size of {name}")
            file = stack.enter_context(archive.open(name))
        digest = hashlib.file_digest(file, "sha256").hexdigest()
        require(digest == expected, f"Unexpected SHA-256 for {name}")
        file.seek(0)
        yield stack.enter_context(io.TextIOWrapper(file, encoding="utf-8", newline=""))


def build(source):
    with source_csv(source, CALENDAR) as stream:
        dates = [r["date"] for r in csv.DictReader(stream)]
        require(dates == DATES, "Calendar is incomplete, shifted or reordered")

    metadata = ["item_id", "dept_id", "cat_id", "store_id", "state_id"]
    keys = list(product(STORES, DEPTS))
    sums = {key: [0] * DAYS for key in keys}
    items = {store: set() for store in STORES}
    with source_csv(source, SALES) as stream:
        reader = csv.reader(stream)
        require(
            next(reader) == metadata + [f"d_{i}" for i in range(1, DAYS + 1)],
            "Unexpected day columns or metadata",
        )
        for line, row in enumerate(reader, 2):
            require(len(row) == len(metadata) + DAYS, f"Unexpected width at row {line}")
            item, dept, cat, store, state = row[:5]
            require(
                (store, dept) in sums
                and item.rsplit("_", 1)[0] == dept
                and cat == dept.split("_")[0]
                and state == store[:2],
                f"Unexpected hierarchy at row {line}",
            )
            require(item not in items[store], f"Duplicate store-item at row {line}")
            items[store].add(item)
            units = list(map(int, row[5:]))
            require(min(units) >= 0, f"Negative sales at row {line}")
            sums[store, dept] = list(map(add, sums[store, dept], units))

    reference = items[STORES[0]]
    require(
        len(reference) == 3049 and all(group == reference for group in items.values()),
        "Expected the same 3,049 item IDs at every store",
    )
    require(Counter(item.rsplit("_", 1)[0] for item in reference) == DEPTS, "Unexpected item mix")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    for i, day in enumerate(dates[:DAYS]):
        for store, dept in keys:
            writer.writerow([day, store, dept, sums[store, dept][i]])
    return output.getvalue().encode("utf-8")


def check(content):
    """Check a panel directly, including zero-sale rows, calendar keys and fingerprint."""
    require(hashlib.sha256(content).hexdigest() == PANEL_SHA256, "Unexpected panel SHA-256")
    rows = csv.reader(io.StringIO(content.decode("utf-8"), newline=""))
    require(next(rows) == COLUMNS, "Unexpected panel header")
    expected = product(DATES[:DAYS], STORES, DEPTS)
    totals = [0] * DAYS
    zeros = 0
    for i, (row, key) in enumerate(zip(rows, expected, strict=True)):
        day, store, dept, value = row
        require((day, store, dept) == key and value.isdecimal(), f"Invalid row for {key}")
        units = int(value)
        totals[i // (len(STORES) * len(DEPTS))] += units
        zeros += units == 0
    require(
        (totals[0], totals[1913], totals[-1]) == (32631, 38793, 54338),
        "Independent daily sales checkpoints failed",
    )
    return f"{DAYS * len(STORES) * len(DEPTS):,} rows, {sum(totals):,} units, {zeros:,} zeros"


def crosscheck(source, content):
    """Independently transpose the source by department and sum its columns."""
    with source_csv(source, CALENDAR) as stream:
        calendar = [row["date"] for row in csv.DictReader(stream)]
    expected = Counter()
    with source_csv(source, SALES) as stream:
        rows = csv.reader(stream)
        header = next(rows)
        dates = [calendar[int(name[2:]) - 1] for name in header[5:]]
        by_store_dept = itemgetter(header.index("store_id"), header.index("dept_id"))
        for (store, dept), group in groupby(rows, key=by_store_dept):
            columns = islice(zip(*group, strict=True), 5, None)
            for day, values in zip(dates, columns, strict=True):
                expected[day, store, dept] += sum(map(int, values))
    rows = csv.DictReader(io.StringIO(content.decode("utf-8"), newline=""))
    for row in rows:
        key = row["date"], row["store"], row["dept"]
        require(expected.pop(key, None) == int(row["units"]), f"Recomputed units differ at {key}")
    require(not expected, "Source has additional keys")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="M5 ZIP file or source CSV directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--output", type=Path, metavar="CSV", help="Create a new CSV outside the repo"
    )
    mode.add_argument("--check", type=Path, metavar="CSV", help="Verify CSV and optionally rebuild")
    args = parser.parse_args()
    if args.output and not args.source:
        parser.error("--output requires a source")
    try:
        if args.output:
            require(not args.output.resolve().is_relative_to(ROOT), "Use an external output path")
            require(not args.output.exists(), "Use a new output file")
        data = build(args.source) if args.output else args.check.read_bytes()
        report = check(data)
        if args.output:
            with args.output.open("xb") as file:
                file.write(data)
        elif args.source:
            crosscheck(args.source, data)
            print("Independent column sums matched every panel row.")
        print(f"{report}\nSHA-256 {PANEL_SHA256}")
    except (OSError, ValueError, BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
