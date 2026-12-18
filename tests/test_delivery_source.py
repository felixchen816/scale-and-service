"""Audit the archived source and independently reconcile shipment-level counts."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from factory_twin.delivery_history import analyze

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/factory_twin/fixtures/deliveries.csv"
PREPARE = ROOT / "scripts/prepare_deliveries.py"


def test_original_is_reproducible_and_pinned(tmp_path):
    copy = tmp_path / "deliveries.csv"
    command = [sys.executable, PREPARE, SOURCE, "--output", copy]
    subprocess.run(command, check=True)
    subprocess.run(command + ["--check"], check=True)
    assert copy.read_bytes() == SOURCE.read_bytes()
    copy.write_bytes(b"edited")
    failed = subprocess.run(command, check=False, capture_output=True)
    assert failed.returncode and b"SHA-256 mismatch" in failed.stderr
    assert copy.read_bytes() == b"edited"


def test_archived_shipments_and_freight_reconcile():
    with SOURCE.open(encoding="utf-8", newline="") as stream:
        rows = [
            {
                "id": line["asn/dn #"],
                "lane": line["country"],
                "service": line["shipment mode"],
                "promise": line["scheduled delivery date"],
                "delivered": line["delivered to client date"],
                "freight": line["freight cost (usd)"],
            }
            for line in csv.DictReader(stream)
        ]
    result = analyze(rows, "2015-12-31")
    assert result["input_rows"] == 10_324
    assert result["duplicate_lines"] == 3_294
    assert result["unique_ids"] == 7_030
    assert result["unidentified"] == 0
    assert len(result["groups"]) == 97
    assert len(result["monthly"]) == 115
    assert len(result["exceptions"]) == 1_050
    assert result["overall"] == {
        "shipments": 7030,
        "eligible": 7020,
        "late": 798,
        "on_time": 6222,
        "pending": 0,
        "overdue": 0,
        "excluded": 10,
        "late_pct": 79800 / 7020,
        "coverage_pct": 702000 / 7030,
        "freight_cents": 6_876_512_767,
        "priced": 6191,
    }
    for key in ["eligible", "late", "on_time", "priced", "freight_cents"]:
        for dimension in ("groups", "monthly"):
            assert sum(g[key] or 0 for g in result[dimension]) == result["overall"][key]
    cases = {s["id"]: s for s in result["shipments"]}
    assert cases["DN-1580"] == {
        "id": "DN-1580",
        "lane": "Mozambique",
        "service": "Air",
        "promise": "2010-01-19",
        "delivered": "2010-01-26",
        "status": "Late",
        "overdue": False,
        "late_days": 7,
        "freight_cents": 181673,
        "lines": 2,
        "reason": "",
    }
    assert cases["ASN-19166"]["status"] == "Excluded"
    assert cases["ASN-19166"]["lines"] == 54

    earlier = analyze(rows, "2014-05-15")
    assert earlier["overall"]["eligible"] == 5863
    assert earlier["overall"]["late"] == 623
    assert earlier["overall"]["overdue"] == 11
    assert earlier["monthly"][-1]["month"] == "2014-05"
    assert all(r["delivered"] <= "2014-05-15" for r in earlier["shipments"])


def shipment(**kwargs):
    return dict(
        {
            "id": "01",
            "lane": "Port",
            "service": "Air",
            "promise": "2024-02-29",
            "delivered": "2/29/2024",
            "freight": "1.25",
        },
        **kwargs,
    )


def test_cutoff_hides_future_actuals_before_grouping():
    rows = [
        shipment(),
        shipment(id="02", delivered="1-Mar-24", freight="100"),
        shipment(id="02", delivered="2024-03-02", freight="500"),
        shipment(id="03", promise="2024-04-04"),
        shipment(id="04", delivered=""),
    ]
    result = analyze(rows, "2024-02-29")
    assert [r["status"] for r in result["shipments"]] == [
        "On time",
        "Pending",
        "Pending",
        "Pending",
    ]
    assert result["shipments"][1]["delivered"] == ""
    assert result["shipments"][1]["late_days"] is None
    assert [r["overdue"] for r in result["shipments"]] == [False, True, False, True]
    assert result["overall"]["freight_cents"] == 125
    assert result["overall"]["late_pct"] == 0
    assert result["overall"]["coverage_pct"] == 25
    assert result["monthly"][0]["shipments"] == 3
    assert len(result["monthly"]) == 1
    assert analyze(rows, "2024-03-02")["overall"]["excluded"] == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"promise": "2024-02-30"},
        {"promise": ""},
        {"promise": "2024-02-27"},
        {"delivered": "unknown"},
        {"delivered": "2024-02-28"},
        {"delivered": ""},
        {"lane": "Another"},
        {"service": "Truck"},
    ],
)
def test_conflicting_or_malformed_lines_do_not_silently_change_counts(changes):
    result = analyze([shipment(), shipment(**changes)], "2024-03-01")
    assert result["overall"]["excluded"] == 1
    assert result["overall"]["eligible"] == 0
    assert result["overall"]["freight_cents"] is None
    assert result["overall"]["late_pct"] is None
    assert result["exceptions"][0]["row"] == 2


@pytest.mark.parametrize(
    "freight",
    [
        "Invoiced Separately",
        "Freight Included in Commodity Cost",
        "1.234",
        "NaN",
        "-1",
        "1.26",
        "See 02 (ID#:1)",
    ],
)
def test_uncertain_price_is_unknown_without_losing_delivery(freight):
    result = analyze([shipment(), shipment(freight=freight)], "2024-03-01")
    assert result["overall"]["on_time"] == 1
    assert result["overall"]["priced"] == 0
    assert result["overall"]["freight_cents"] is None
    assert "freight" in result["exceptions"][0]["reason"]


def test_repeated_numeric_charge_counts_once_and_explicit_zero_is_known():
    rows = [shipment(), shipment(freight="$1.25"), shipment(id="02", freight="0", service="")]
    result = analyze(rows, "2024-03-01")
    assert result["overall"]["priced"] == 2
    assert result["overall"]["freight_cents"] == 125
    assert result["shipments"][1]["service"] == "(Unknown)"


def test_invalid_identifiers_cannot_inflate_denominator_or_echo_contacts():
    rows = [shipment(id=""), shipment(id="example@example.org"), shipment(private="123456")]
    result = analyze(rows, "2024-03-01")
    assert result["unidentified"] == 2
    assert len(result["exceptions"]) == 2
    assert result["overall"]["shipments"] == 1
    assert "example.org" not in json.dumps(result)
    assert "123456" not in json.dumps(result)


def test_bounds_and_empty():
    assert analyze([], "2024-03-01")["overall"]["coverage_pct"] is None
    for bad in ["2024-02-31", "2/1/2024", "2100-01-01", "1899-12-31", None]:
        with pytest.raises(ValueError, match="as_of"):
            analyze([], bad)
    with pytest.raises(ValueError, match="25,000"):
        analyze([shipment()] * 25001, "2024-03-01")
    assert analyze([shipment()] * 25000, "2024-03-01")["overall"]["eligible"] == 1
