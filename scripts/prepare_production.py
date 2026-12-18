"""Reproduce the six-column fixture from David et al. (2026), CC BY 4.0.

Source https://doi.org/10.5281/zenodo.18146866
License https://creativecommons.org/licenses/by/4.0/
See docs/production-source.md for the source mapping and limitations.
"""

import argparse
import csv
import hashlib
import io
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

SOURCE = "https://zenodo.org/api/records/18146866/files/production_raw.xlsx/content"
SOURCE_SHA256 = "0b1680dc522a74eb2f88e3e9881be44432eb73de2cd555084f5a8243923a359c"
SOURCE_SIZE = 128_423
FIXTURE = Path(__file__).resolve().parents[1] / "src/factory_twin/fixtures/production.csv"
FIELDS = ("batch_id", "sku", "station", "start", "end", "quantity")
EXPECTED = (
    "date",
    "product_type_l",
    "production_units",
    "liters_produced",
    "production_start_time",
    "production_end_time",
    "efficiency",
    "gallons_per_hour",
    "monitored_time_dec",
    "operation_time_dec",
    "pause_time_dec",
)


def _clock(day, fraction):
    """Treat the Excel clock as an unzoned wall time. Round each endpoint once."""
    if not 0 <= fraction < 1:
        raise ValueError("clock value outside a day")
    return (day + timedelta(seconds=round(86400 * fraction))).isoformat()


def _normalize(row_number, values):
    day, size, units, liters, start, end = map(Decimal, values)
    if day != int(day) or units != int(units) or units <= 0 or size not in (3, 5):
        raise ValueError(f"unexpected date, product or count at row {row_number}")
    if liters != units * size or start >= end:
        raise ValueError(f"volume or clock check failed at row {row_number}")
    date = datetime(1899, 12, 30) + timedelta(days=int(day))
    return (
        f"Z18146866-R{row_number}",
        f"{int(size)}L",
        "Bottling",
        _clock(date, start),
        _clock(date, end),
        int(units),
    )


def prepare(source: Path) -> tuple[bytes, list[int]]:
    """Parse only the pinned public workbook. User uploads must never reach this reader."""
    with source.open("rb") as file:
        raw = file.read(SOURCE_SIZE + 1)
    if len(raw) != SOURCE_SIZE or hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("Expected the original Zenodo 18146866 workbook. SHA-256 mismatch.")

    with ZipFile(io.BytesIO(raw)) as archive:
        strings = [
            "".join(item.itertext())
            for item in ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
        ]
        # In this exact workbook sheet2 is daily_operation_summary.
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet2.xml"))
        rows = sheet.find("{*}sheetData")

    if rows is None or len(rows) != 60:
        raise ValueError("unexpected daily_operation_summary dimensions")
    headers = tuple(strings[int(cell.findtext("{*}v"))] for cell in rows[0])
    if headers != EXPECTED:
        raise ValueError("unexpected daily_operation_summary columns")

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(FIELDS)
    inconsistent = []
    for row in rows[1:]:
        number = int(row.attrib["r"])
        values = [cell.findtext("{*}v") for cell in row]
        writer.writerow(_normalize(number, values[:6]))
        start, end = map(Decimal, values[4:6])
        monitored, running, paused = map(Decimal, values[8:11])
        if abs((end - start) * 86400 - monitored * 3600) > 1:
            raise ValueError(f"window and monitored hours disagree at row {number}")
        if abs(monitored - running - paused) * 3600 > 1:
            inconsistent.append(number)
    return buffer.getvalue().encode("utf-8"), inconsistent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path, help=f"Local copy of {SOURCE}")
    parser.add_argument("--output", type=Path, default=FIXTURE)
    parser.add_argument("--check", action="store_true", help="Compare bytes without writing")
    args = parser.parse_args()
    try:
        normalized, inconsistent = prepare(args.workbook)
        if args.check:
            if args.output.read_bytes() != normalized:
                parser.error("fixture differs from the normalized workbook")
        else:
            args.output.write_bytes(normalized)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        "Adapted 59 records from David, Monson & Soares Junior (2026), Zenodo 18146866, CC BY 4.0"
    )
    print(f"Operating + paused hours differ from monitored by over 1 s at {len(inconsistent)} rows")
    print(f"Rows {inconsistent}. Only observed endpoints and units inform elapsed rates.")
    print(f"Source SHA-256 {SOURCE_SHA256}")
    print(f"CSV SHA-256    {hashlib.sha256(normalized).hexdigest()}")


if __name__ == "__main__":
    main()
