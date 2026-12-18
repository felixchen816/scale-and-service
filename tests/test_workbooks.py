"""Exercise plain values, operational roundtrips and workbook input budgets."""

import io
from datetime import date, datetime
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook, load_workbook

from factory_twin.networks import network_example
from factory_twin.operations import NETWORK_TABLES, PLAN_TABLES, fields, normalize
from factory_twin.operations_web import example_plan
from factory_twin.scale import evaluate
from factory_twin.workbooks import (
    MAX_BYTES,
    MAX_EXPANDED,
    SETTINGS,
    read_plan,
    read_sheet,
    workbook,
)


def _save(book):
    stream = io.BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def _with_part(raw, name, value):
    out = io.BytesIO()
    with (
        ZipFile(io.BytesIO(raw)) as original,
        ZipFile(out, "w", compression=ZIP_DEFLATED) as target,
    ):
        for path in original.namelist():
            if path != name:
                target.writestr(path, original.read(path))
        target.writestr(name, value)
    return out.getvalue()


def test_version_2_workspace_roundtrip_keeps_all_seven_tables_and_settings():
    data = example_plan()
    raw = workbook(data)
    expected = normalize(data)
    assert normalize(read_plan(raw)) == expected
    first = read_sheet(raw)
    assert first["sheets"] == ["settings", *PLAN_TABLES]
    assert first["sheet"] == "settings"
    assert first["rows"] == [SETTINGS, [str(data[key]) for key in SETTINGS]]
    order = read_sheet(raw, "orders")
    assert order["rows"][0] == fields("orders")
    assert len(order["rows"]) == len(data["orders"]) + 1
    assert all(type(v) is str for row in order["rows"] for v in row)
    with pytest.raises(ValueError, match="existing worksheet"):
        read_sheet(raw, "wrong")


@pytest.fixture
def network():
    return {
        "version": 1,
        "start_date": "2024-02-29",
        "days": 28,
        "scale_pct": 125,
        "target_pct": "98.50",
        "cadence_days": 7,
        "currency": "EUR",
        "depots": [{"dc": "001", "daily_cost": "120", "holding": "0.06"}],
        "supply": [
            {
                "dc": "001",
                "sku": "03",
                "capacity": "2300",
                "on_hand": "240",
                "unit_cost": "5.25",
                "tier_cases": "500",
                "tier_cost": "4.85",
            }
        ],
        "lanes": [
            {
                "lane": "N",
                "dc": "001",
                "truck_cases": "180",
                "lead_days": "1",
                "truck_cost": "90",
                "drop_cost": "10",
            }
        ],
        "outlets": [
            {
                "outlet": "0001",
                "lane": "N",
                "sku": "03",
                "on_hand": "30",
                "safety": "15",
                "holding": "0.10",
                "daily_cases": "8",
            }
        ],
        "demand": [{"outlet": "0001", "sku": "03", "date": "2024-03-01", "cases": "14"}],
    }


def test_network_roundtrip_and_distinct_workspaces(network):
    raw = workbook(network, network=True)
    assert read_plan(raw, network=True) == network
    settings = read_sheet(raw)
    assert settings["sheets"] == ["settings", *NETWORK_TABLES]
    assert settings["rows"][1] == ["1", "2024-02-29", "28", "125", "98.50", "7", "EUR"]
    assert read_sheet(raw, "supply")["rows"][0] == fields("supply")
    with pytest.raises(ValueError, match="settings"):
        read_plan(raw)
    with pytest.raises(ValueError, match="settings"):
        read_plan(workbook(example_plan()), network=True)
    with pytest.raises(ValueError, match="integer version"):
        workbook({**network, "version": "1"}, network=True)


def test_network_example_recomputes_identical_results_from_excel():
    original = network_example("tea")
    restored = read_plan(workbook(original, network=True), network=True)
    assert evaluate(restored) == evaluate(original)


def test_network_named_headers_dates_and_empty_demand_sheet(network):
    network["demand"] = []
    book = load_workbook(io.BytesIO(workbook(network, network=True)))
    book["settings"]["B2"] = date(2024, 2, 29)
    book["settings"]["B2"].number_format = "yyyy-mm-dd"
    for row in book["supply"].iter_rows():
        row[0].value, row[1].value = row[1].value, row[0].value
    assert read_plan(_save(book), network=True) == network
    del book["demand"]
    with pytest.raises(ValueError, match="Missing sheet demand"):
        read_plan(_save(book), network=True)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version", 2),
        ("start_date", "2023-02-29"),
        ("start_date", "20240301"),
        ("days", 0),
        ("days", 91),
        ("scale_pct", "1.5"),
        ("scale_pct", 501),
        ("target_pct", "100.01"),
        ("target_pct", "2.345"),
        ("cadence_days", 1),
        ("cadence_days", 15),
        ("currency", "ZZZ"),
    ],
)
def test_network_invalid_settings_rejected_on_export_and_import(network, field, value):
    book = load_workbook(io.BytesIO(workbook(network, network=True)))
    with pytest.raises(ValueError, match=field):
        workbook({**network, field: value}, network=True)
    for header in book["settings"][1]:
        if header.value == field:
            book["settings"].cell(2, header.column).value = value
    with pytest.raises(ValueError, match=field):
        read_plan(_save(book), network=True)


def test_network_uses_shared_table_limits_and_literal_text(network):
    network["demand"][0]["outlet"] = "=unsafe"
    raw = workbook(network, network=True)
    assert read_plan(raw, network=True)["demand"][0]["outlet"] == "=unsafe"
    network["depots"] *= 101
    with pytest.raises(ValueError, match="depots"):
        workbook(network, network=True)


def test_whitelist_and_literal_values():
    data = example_plan()
    samples = [
        "00123",
        "=1+2",
        "+100",
        "-001",
        "@note",
        "https://example.org",
        "#N/A",
        "FO_x1234_tag",
        "Štítky & <tags>",
    ]
    data["actuals"] = [{"id": s} for s in samples]
    data["private_note"] = "do not export"
    raw = workbook(data)
    book = load_workbook(io.BytesIO(raw))
    ids = list(book["actuals"]["A"])[1:]
    assert [cell.value for cell in ids] == samples
    assert all(
        cell.data_type == "s" and cell.hyperlink is None and cell.number_format == "@"
        for cell in ids
    )
    assert book["actuals"].freeze_panes == "A2"
    assert [row["id"] for row in read_plan(raw)["actuals"]] == samples
    book.create_sheet("Other").append(["unrelated"])
    restored = read_plan(_save(book))
    assert set(restored) == {"version", *SETTINGS, *PLAN_TABLES}


@pytest.mark.parametrize("value", ["FOx005F_tag", "FO_x005F_tag", "x005F_"])
def test_ambiguous_excel_escape_never_silently_changes_identifiers(value):
    data = example_plan()
    data["actuals"] = [{"id": value}]
    with pytest.raises(ValueError, match="x005F_"):
        workbook(data)

    data["actuals"] = [{"id": "test_marker"}]
    raw = workbook(data)
    with ZipFile(io.BytesIO(raw)) as archive:
        text = archive.read("xl/sharedStrings.xml").replace(b"test_marker", value.encode())
    with pytest.raises(ValueError, match="x005F_"):
        read_plan(_with_part(raw, "xl/sharedStrings.xml", text))


def test_selection_and_excel_dates():
    book = Workbook()
    second = book.create_sheet("Plan B")
    book.active.append(["ignored"])
    second.append(["ticket", "date", "when", "optional"])
    second.append(["00041", date(2024, 2, 29), datetime(2024, 2, 29, 15, 32, 55)])
    result = read_sheet(_save(book), "Plan B")
    assert result["sheet"] == "Plan B"
    assert result["rows"] == [
        ["ticket", "date", "when", "optional"],
        ["00041", "2024-02-29", "2024-02-29T15:32:55", ""],
    ]


def test_import_by_header_and_name():
    book = load_workbook(io.BytesIO(workbook(example_plan())))
    for cells in book["settings"].iter_rows():
        cells[0].value, cells[1].value = cells[1].value, cells[0].value
    assert normalize(read_plan(_save(book))) == normalize(example_plan())
    book = load_workbook(io.BytesIO(workbook(example_plan())))
    del book["actuals"]
    with pytest.raises(ValueError, match="Missing sheet actuals"):
        read_plan(_save(book))


def test_unselected_sheets_are_checked_before_returning_values():
    book = Workbook()
    book.active.append(["IDs"])
    hidden = book.create_sheet("Notes")
    hidden.sheet_state = "hidden"
    hidden.append(["=3+4"])
    with pytest.raises(ValueError, match="Formulas"):
        read_sheet(_save(book))


def test_links_macros_and_embedded_parts_are_not_imported():
    book = Workbook()
    book.active["A1"] = "reference"
    book.active["A1"].hyperlink = "https://example.org"
    with pytest.raises(ValueError, match="links"):
        read_sheet(_save(book))
    raw = workbook(example_plan())
    with pytest.raises(ValueError, match="macros"):
        read_plan(_with_part(raw, "xl/vbaProject.bin", b""))
    with pytest.raises(ValueError, match="24 MiB"):
        read_sheet(_with_part(raw, "xl/sharedStrings.xml", b" " * (MAX_EXPANDED + 1)))


@pytest.mark.parametrize(
    ("cell", "value", "message"),
    [
        ("A25002", "text", "25,000"),
        ("BM1", "text", "64 columns"),
        ("J25001", "text", "200,000 cells"),
        ("A2", "x" * 513, "512 characters"),
        ("A2", "#N/A", "spreadsheet errors"),
        ("B1", "id", "unique"),
        ("B2", "unexpected", "header"),
    ],
)
def test_excel_shape_and_content_limits(cell, value, message):
    book = Workbook()
    book.active["A1"] = "ID"
    book.active[cell] = value
    with pytest.raises(ValueError, match=message):
        read_sheet(_save(book))


def test_total_work_limit_includes_all_sheets():
    book = Workbook()
    for page in [book.active, book.create_sheet("Two")]:
        page["A1"] = "ID"
        page["F20000"] = "value"
    with pytest.raises(ValueError, match="200,000 cells"):
        read_sheet(_save(book))


def test_disallow_oversized_or_invalid_documents():
    with pytest.raises(ValueError, match="4 MiB"):
        read_sheet(b" " * (MAX_BYTES + 1))
    with pytest.raises(ValueError, match="xlsx"):
        read_plan(b"not an Excel file")
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        for i in range(81):
            archive.writestr(f"{i}.xml", b"")
    with pytest.raises(ValueError, match="80 parts"):
        read_sheet(stream.getvalue())
    raw = workbook(example_plan())
    with pytest.raises(ValueError, match="Unreadable"):
        read_sheet(_with_part(raw, "xl/workbook.xml", b"malformed"))
