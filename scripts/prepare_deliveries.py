"""Verify the original Doby (2023) USAID CSV, CC BY-ND 4.0, unchanged.

See docs/delivery-source.md for the pinned archive, attribution and schema.
No network access is needed to verify the bundled copy.
"""

import argparse
import csv
import hashlib
import io
from pathlib import Path

SOURCE = (
    "https://web.archive.org/web/20241217023901id_/"
    "https://data.usaid.gov/api/views/a3rc-nmf6/rows.csv?accessType=DOWNLOAD"
)
SOURCE_SIZE = 3_820_996
SOURCE_SHA256 = "c9ca9530539e7dbf37b377f3fcd383e1faa81c8e41c707e280b20a485508a537"
FIXTURE = Path(__file__).resolve().parents[1] / "src/factory_twin/fixtures/deliveries.csv"
MAPPING = {
    "id": "asn/dn #",
    "lane": "country",
    "service": "shipment mode",
    "promise": "scheduled delivery date",
    "delivered": "delivered to client date",
    "freight": "freight cost (usd)",
}


def prepare(source: Path) -> bytes:
    """Check exact bytes and the unit of observation before any local copy."""
    with source.open("rb") as file:
        raw = file.read(SOURCE_SIZE + 1)
    if len(raw) != SOURCE_SIZE or hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("Expected the pinned USAID a3rc-nmf6 CSV. SHA-256 mismatch.")
    lines = set()
    first_lines = set()
    shipments = set()
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8", newline="") as text:
        reader = csv.DictReader(text, strict=True)
        if not set(MAPPING.values()).issubset(reader.fieldnames):
            raise ValueError("Unexpected USAID columns.")
        for row in reader:
            shipment_id = row[MAPPING["id"]]
            if shipment_id == "" or row["id"] in lines:
                raise ValueError("Expected shipment IDs and unique source line IDs.")
            lines.add(row["id"])
            shipments.add(shipment_id)
            if row["first line designation"] == "true":
                if shipment_id in first_lines:
                    raise ValueError("More than one first line for one shipment.")
                first_lines.add(shipment_id)
    if len(lines) != 10_324 or len(shipments) != 7_030 or shipments != first_lines:
        raise ValueError("Unexpected counts or missing shipment first lines.")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv", type=Path, nargs="?", default=FIXTURE, help=f"Local copy of {SOURCE}"
    )
    parser.add_argument("--output", type=Path, default=FIXTURE)
    parser.add_argument("--check", action="store_true", help="Compare bytes without writing")
    args = parser.parse_args()
    try:
        verified = prepare(args.csv)
        if args.check or args.output.exists():
            if prepare(args.output) != verified:
                raise ValueError("The destination differs from the original CSV.")
        else:
            with args.output.open("xb") as target:
                target.write(verified)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("Doby (2023), USAID a3rc-nmf6, CC BY-ND 4.0. Original CSV unchanged.")
    print("Verified 10,324 line items, 7,030 shipments and one designated first line each.")
    print(f"SHA-256 {SOURCE_SHA256}")


if __name__ == "__main__":
    main()
