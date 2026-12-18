"""Bounded .xlsx exchange for plain tables, dispatch plans and scale networks."""

import io
import math
import re
import struct
from contextlib import contextmanager
from datetime import date, datetime, time
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml.ElementTree import iterparse
from openpyxl import load_workbook
from openpyxl.styles.numbers import is_datetime
from openpyxl.utils.cell import coordinate_to_tuple

from .operations import (
    CURRENCIES,
    MAX_INPUT,
    NETWORK_TABLES,
    PLAN_TABLES,
    VERSION,
    BadData,
    amount,
    fields,
    tabular,
)

MAX_BYTES = 4 * 1024 * 1024
MAX_EXPANDED = 24 * 1024 * 1024
MAX_MEMBERS = 80
MAX_SHEETS = 16
MAX_ROWS = 25_001
MAX_COLUMNS = 64
MAX_CELLS = 200_000
MAX_TEXT = 512
SETTINGS = ["as_of", "horizon", "timezone", "buffer_min", "currency"]
NETWORK_SETTINGS = [
    "version",
    "start_date",
    "days",
    "scale_pct",
    "target_pct",
    "cadence_days",
    "currency",
]
CELL = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
SHEET = re.compile(r"xl/worksheets/sheet[0-9]+\.xml")
PART = re.compile(
    r"\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core|custom)\.xml|"
    r"xl/(?:workbook|styles|sharedStrings)\.xml|xl/_rels/workbook\.xml\.rels|"
    r"xl/(?:theme/theme[0-9]+\.xml|worksheets/_rels/sheet[0-9]+\.xml\.rels)"
)


def _check_envelope(raw):
    """Bound even the ZIP directory before the general-purpose reader allocates entries."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise BadData("Upload one unencrypted .xlsx file up to 4 MiB.")
    if not raw.startswith(b"PK\x03\x04") or raw[-22:-18] != b"PK\x05\x06":
        raise BadData("Save a plain .xlsx file without encryption, macros or ZIP comments.")
    count, size, offset = struct.unpack_from("<HII", raw, len(raw) - 12)
    if count > MAX_MEMBERS or size > 64 * 1024 or offset + size != len(raw) - 22:
        raise BadData("Workbook ZIP directory is too large or invalid. Use up to 80 parts.")


def _coordinate(ref):
    if not CELL.fullmatch(ref):
        raise BadData("Use a regular Excel grid with cell references.")
    row, col = coordinate_to_tuple(ref)
    if row > MAX_ROWS or col > MAX_COLUMNS:
        raise BadData("Use at most 25,000 records plus headers and 64 columns per sheet.")
    return row, col


def _scan(stream, grid):
    """Validate all parts, including hidden and unselected sheets, before openpyxl."""
    height = width = depth = nodes = last_row = last_col = strings = 0
    shared = None
    names = set()
    for event, elem in iterparse(stream, events=("start", "end"), forbid_dtd=True):
        tag = elem.tag.rsplit("}", 1)[-1]
        if event == "end":
            if tag == "definedName" and not re.fullmatch(
                r"(?:'[^!]{1,63}'|[^!]{1,31})!\$[A-Z]{1,2}\$[0-9]{1,5}:\$[A-Z]{1,2}\$[0-9]{1,5}",
                elem.text or "",
            ):
                raise BadData("Remove defined names and formulas before importing.")
            if tag in {"v", "t"} and len(elem.text or "") > MAX_TEXT:
                raise BadData("Use cells of at most 512 characters.")
            if tag == "t" and shared is not None:
                shared += elem.text or ""
                if len(shared) > MAX_TEXT:
                    raise BadData("Use cells of at most 512 characters.")
            if tag == "si":
                # openpyxl strips every x005F_ from shared strings, even inside IDs.
                # Allow genuine Excel escapes for literal _xNNNN_ text only.
                literal = re.sub(r"_x005F_(?=x[0-9A-Fa-f]{4}_)", "_", shared or "")
                if "x005F_" in literal:
                    raise BadData("Excel may alter x005F_ text. Use CSV or JSON to preserve IDs.")
                shared = None
            depth -= 1
            elem.clear()
            continue
        nodes += 1
        depth += 1
        if depth > 40 or (not grid and nodes > 240_000) or nodes > 700_000:
            raise BadData("Workbook structure is too complex. Export values only.")
        if tag in {"f", "formula", "formula1", "formula2", "calculatedColumnFormula"}:
            raise BadData("Formulas are unsupported. Paste values only on every sheet.")
        if tag == "definedName" and elem.get("name") != "_xlnm._FilterDatabase":
            raise BadData("Remove defined names and formulas before importing.")
        if tag in {"hyperlink", "externalReference", "oleObject", "externalLink"} or (
            tag == "Relationship"
            and (elem.get("TargetMode", "").lower() == "external" or ":" in elem.get("Target", ""))
        ):
            raise BadData("Remove links and external references before importing.")
        if "macroenabled" in elem.get("ContentType", "").lower():
            raise BadData("Save a macro-free .xlsx file.")
        if tag == "si":
            strings += 1
            shared = ""
        if tag == "sheet":
            title = elem.get("name", "").casefold()
            if not title or len(title) > 31 or title in names or len(names) >= MAX_SHEETS:
                raise BadData("Use up to 16 sheets with distinct names of at most 31 characters.")
            names.add(title)
        if not grid:
            continue
        if tag == "dimension" and elem.get("ref"):
            for ref in elem.get("ref").split(":"):
                row, col = _coordinate(ref)
                if row * col > MAX_CELLS:
                    raise BadData("Worksheet exceeds 200,000 cells. Trim unused rows and columns.")
        if tag == "row":
            row = int(elem.get("r", "0"))
            if not last_row < row <= MAX_ROWS:
                raise BadData("Use ordered rows and at most 25,000 records plus a header.")
            last_row, last_col = row, 0
            height = row
        if tag == "c":
            row, col = _coordinate(elem.get("r", ""))
            if row != last_row or col <= last_col:
                raise BadData("Check for duplicate or unordered cell references.")
            last_col = col
            width = max(width, col)
    return height * max(1, width), nodes, strings


def _preflight(raw):
    _check_envelope(raw)
    with ZipFile(io.BytesIO(raw)) as archive:
        parts = archive.infolist()
        if len(parts) > MAX_MEMBERS or len({p.filename.lower() for p in parts}) != len(parts):
            raise BadData("Too many or duplicate workbook parts.")
        if sum(p.file_size for p in parts) > MAX_EXPANDED:
            raise BadData("Expanded workbook exceeds 24 MiB. Export a smaller date range.")
        if sum(bool(SHEET.fullmatch(p.filename)) for p in parts) > MAX_SHEETS:
            raise BadData("Use at most 16 sheets.")
        cells = total_nodes = total_strings = 0
        for part in parts:
            grid = bool(SHEET.fullmatch(part.filename))
            if part.flag_bits & 1 or part.compress_type not in (ZIP_DEFLATED, ZIP_STORED):
                raise BadData("Save a plain, unencrypted .xlsx file.")
            if not grid and not PART.fullmatch(part.filename):
                raise BadData("Use plain .xlsx sheets without macros, links or embedded objects.")
            if not grid:
                limit = 8 * 1024 * 1024 if part.filename == "xl/sharedStrings.xml" else 512 * 1024
                if part.file_size > limit:
                    raise BadData("Too much shared text or formatting. Export values only.")
            with archive.open(part) as stream:
                work, nodes, strings = _scan(stream, grid)
            cells += work
            total_nodes += nodes
            total_strings += strings
            if cells > MAX_CELLS or total_nodes > 900_000 or total_strings > 100_000:
                raise BadData("Limit the workbook to 200,000 cells and 100,000 shared strings.")


@contextmanager
def _open(raw):
    try:
        _preflight(raw)
        book = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False, data_only=False)
        try:
            if not 1 <= len(book.worksheets) <= MAX_SHEETS:
                raise BadData("Choose a workbook with 1 to 16 worksheets.")
            if len({s.casefold() for s in book.sheetnames}) != len(book.sheetnames):
                raise BadData("Give each sheet a distinct name.")
            yield book
        finally:
            book.close()
    except BadData:
        raise
    except Exception:  # noqa: BLE001 - malformed documents may raise parser-specific exceptions
        # XML and workbook parsers can include cell contents in their exception messages.
        raise BadData("Unreadable .xlsx. Save a clean, values-only copy and try again.") from None


def _value(cell):
    value = cell.value
    if value is None:
        return ""
    if cell.data_type in {"f", "e"}:
        raise BadData("Resolve formulas and spreadsheet errors, then paste values only.")
    if (
        isinstance(value, datetime)
        and is_datetime(cell.number_format) == "date"
        and value.time() == time.min
    ):
        value = value.date()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        raise BadData("Use finite numbers only.")
    text = str(value)
    if len(text) > MAX_TEXT:
        raise BadData("Use cells of at most 512 characters.")
    return text


def _rows(ws, budget):
    # Ignore stale dimensions: inspect every cell that actually occurred in the XML.
    ws.reset_dimensions()
    rows = []
    for cells in ws.iter_rows():
        row = [_value(cell) for cell in cells]
        while row and not row[-1]:
            row.pop()
        if not row:
            if not rows:
                raise BadData("Put column headers on the first row.")
            continue
        budget[0] -= sum(len(v.encode("utf-8")) + 3 for v in row)
        if budget[0] < 0:
            raise BadData("Decoded sheet values exceed 8 MiB. Split this file by period.")
        if not rows:
            row = [v.strip() for v in row]
            if not all(row) or len({v.casefold() for v in row}) != len(row):
                raise BadData("Use unique, nonempty column headers in row 1.")
        else:
            if len(row) > len(rows[0]):
                raise BadData("Give every populated column a header in row 1.")
            row.extend([""] * (len(rows[0]) - len(row)))
        rows.append(row)
    if not rows:
        raise BadData("Choose a nonempty sheet with column headers in row 1.")
    return rows


def read_sheet(raw: bytes, sheet: str = "") -> dict:
    with _open(raw) as book:
        name = sheet or book.sheetnames[0]
        if name not in book.sheetnames:
            raise BadData("Select an existing worksheet by name.")
        return {"sheets": book.sheetnames, "sheet": name, "rows": _rows(book[name], [MAX_INPUT])}


def _network_settings(values):
    """Keep the workbook settings consistent with the scale engine's input units."""
    data = {key: str(values.get(key, "")).strip() for key in NETWORK_SETTINGS}
    if data["version"] != "1":
        raise BadData("Use scale network version 1.")
    data["version"] = 1
    try:
        start = date.fromisoformat(data["start_date"])
        if start.isoformat() != data["start_date"] or not 1970 <= start.year <= 2100:
            raise ValueError
    except ValueError:
        raise BadData("settings · start_date needs YYYY-MM-DD in 1970–2100.") from None
    if data["currency"] not in CURRENCIES:
        raise BadData("settings · choose a supported currency code.")
    for key, low, high in (("days", 1, 90), ("scale_pct", 1, 500), ("cadence_days", 2, 14)):
        try:
            data[key] = amount(data[key], minimum=low, maximum=high)
        except ValueError:
            raise BadData(f"settings · {key} needs a whole number from {low} to {high}.") from None
    try:
        amount(data["target_pct"], scale=100, maximum=10_000)
    except ValueError:
        raise BadData("settings · target_pct needs 0–100 with up to two decimals.") from None
    # A trailing third zero is allowed by the amount parser. Retain at most hundredths.
    data["target_pct"] = re.sub(r"(\.[0-9]{2})0$", r"\1", data["target_pct"])
    return data


def read_plan(raw: bytes, network: bool = False) -> dict:
    """Consume only the named planning sheets, keeping every table cell as text."""
    with _open(raw) as book:
        budget = [MAX_INPUT]
        data = {} if network else {"version": VERSION}
        settings = NETWORK_SETTINGS if network else SETTINGS
        tables = NETWORK_TABLES if network else PLAN_TABLES
        for name in ("settings", *tables):
            if name not in book.sheetnames:
                raise BadData(f"Missing sheet {name}. Start with the workspace template.")
            headers, *values = _rows(book[name], budget)
            expected = settings if name == "settings" else fields(name)
            if set(headers) != set(expected):
                raise BadData(f"{name} needs exactly these columns — {', '.join(expected)}.")
            records = [dict(zip(headers, row, strict=True)) for row in values]
            if name == "settings":
                if len(records) != 1:
                    raise BadData("settings needs one row of values under the header.")
                data.update(_network_settings(records[0]) if network else records[0])
            else:
                data[name] = tabular(name, records)
        return data


def workbook(data: dict, network: bool = False) -> bytes:
    """Write a portable plan in memory. All source cells are literal text."""
    import xlsxwriter

    if not isinstance(data, dict):
        raise BadData("Export a planning input object.")
    if network:
        if type(data.get("version", 1)) is not int:
            raise BadData("Use integer version 1 for a scale network.")
        values = _network_settings(
            {"version": 1, "scale_pct": 100, "target_pct": 95, "cadence_days": 3, **data}
        )
        keys = NETWORK_SETTINGS
    else:
        if data.get("version") != VERSION:
            raise BadData("Export a version 2 plan.")
        values = {"buffer_min": "0", **data}
        keys = SETTINGS
    settings = [values.get(key, "") for key in keys]
    if any(
        type(s) not in (str, int) or len(str(s)) > 150 or not str(s).isprintable() for s in settings
    ):
        raise BadData("Use short, printable text for the settings.")
    tables = {"settings": [keys, [str(s) for s in settings]]}
    for name in NETWORK_TABLES if network else PLAN_TABLES:
        headers = fields(name)
        items = tabular(name, data.get(name, []))
        tables[name] = [headers, *([item[col] for col in headers] for item in items)]
    total = sum(len(v.encode("utf-8")) + 3 for rows in tables.values() for row in rows for v in row)
    if total > MAX_INPUT:
        raise BadData("Workbook text exceeds 8 MiB. Export a smaller date range.")
    stream = io.BytesIO()
    options = {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    with xlsxwriter.Workbook(stream, options) as book:
        header = book.add_format(
            {"bg_color": "#104B50", "font_color": "#FFFFFF", "bold": True, "valign": "vcenter"}
        )
        literal = book.add_format({"num_format": "@", "font_color": "#133B62"})
        for name, rows in tables.items():
            ws = book.add_worksheet(name)
            ws.freeze_panes(1, 0)
            ws.set_row(0, 23)
            ws.set_tab_color("#BA6320" if name == "settings" else "#17656B")
            for c, col in enumerate(zip(*rows, strict=True)):
                width = max(14, min(64, max(map(len, col)) + 5))
                ws.set_column(c, c, width, literal)
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    ws.write_string(i, j, value, literal if i else header)
    output = stream.getvalue()
    if len(output) > MAX_BYTES:
        raise BadData("The workbook exceeds the 4 MiB import limit. Export fewer rows.")
    _preflight(output)
    return output
