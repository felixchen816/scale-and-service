"""Reconcile the published retail extract and exercise the source conversion rules."""

import csv
import hashlib
import io
from collections import Counter
from datetime import date, timedelta
from itertools import product

import pytest

from scripts.prepare_retail import (
    DAYS,
    FIXTURE,
    PANEL_SHA256,
    STOCK_FIXTURE,
    STOCK_SHA256,
    opening_stock,
    panel,
    prepare,
)


def test_sales_source_is_balanced_and_matches_independently_counted_totals():
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == PANEL_SHA256
    with FIXTURE.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == ["date", "store", "sku", "demand"]
        rows = list(reader)
    days = [(date(2025, 12, 11) + timedelta(days=i)).isoformat() for i in range(14)]
    stores = {row["store"] for row in rows}
    totals = {"PROD-140871": 248, "PROD-175334": 270, "PROD-175338": 315}
    assert len(stores) == 40
    assert [(r["date"], r["store"], r["sku"]) for r in rows] == list(
        product(days, sorted(stores), totals)
    )
    by_item, by_day = Counter(), Counter()
    for row in rows:
        assert row["demand"].isdecimal()
        by_item[row["sku"]] += int(row["demand"])
        by_day[row["date"]] += int(row["demand"])
    assert by_item == totals
    assert list(by_day.values()) == [5, 13, 595, 9, 10, 9, 7, 17, 28, 26, 19, 23, 34, 38]
    assert sum(r["demand"] != "0" for r in rows) == 259
    assert {(r["store"], r["sku"]) for r in rows if r["demand"] != "0"} == set(
        product(stores, totals)
    )


def sales():
    """Tiny, controlled test input with one qualifying sale per store and day."""
    return [
        {
            "Transaction Date": day,
            "Store": str(store),
            "Product No": "ABC"[idx % 3],
            "Is Return": "0",
            "Qty Sold": "1.0000",
        }
        for store in range(40)
        for idx, day in enumerate(DAYS)
    ]


def test_sum_recorded_units_skip_returns_and_exclude_outside_window():
    rows = sales()
    rows.extend(
        [
            {**rows[0], "Qty Sold": "2.0000"},
            {**rows[0], "Qty Sold": "-1.0000", "Is Return": "1"},
            {**rows[0], "Transaction Date": "2025-12-10"},
            {**rows[0], "Product No": "D"},
        ]
    )
    result = list(csv.DictReader(io.StringIO(panel(rows).decode())))
    assert [r["demand"] for r in result[:3]] == ["3", "0", "0"]
    assert {r["sku"] for r in result} == {"A", "B", "C"}
    assert sum(int(r["demand"]) for r in result) == 562


def test_never_fill_missing_store_days_or_absent_assortments():
    rows = sales()
    with pytest.raises(ValueError, match="daily sales coverage"):
        panel(rows[1:])
    for row in rows:
        if row["Store"] == "0" and row["Product No"] == "C":
            row["Product No"] = "A"
    with pytest.raises(ValueError, match="all 40 stores"):
        panel(rows)


@pytest.mark.parametrize("qty", ["-1", "1.5"])
def test_do_not_round_or_hide_malformed_sales(qty):
    rows = sales()
    rows[0]["Qty Sold"] = qty
    with pytest.raises(ValueError, match="nonnegative"):
        panel(rows)


def test_wrong_source_rejected(tmp_path):
    wrong = tmp_path / "source.csv"
    wrong.write_text("invalid", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        prepare(wrong)


def test_prior_day_inventory_matches_the_exact_store_and_product_pairs():
    assert hashlib.sha256(STOCK_FIXTURE.read_bytes()).hexdigest() == STOCK_SHA256
    with STOCK_FIXTURE.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == ["store", "sku", "on_hand"]
        rows = list(reader)
    with FIXTURE.open(encoding="utf-8", newline="") as stream:
        pairs = {(r["store"], r["sku"]) for r in csv.DictReader(stream)}
    assert len(rows) == 120
    assert [(r["store"], r["sku"]) for r in rows] == sorted(pairs)
    totals = Counter()
    for row in rows:
        assert 1 <= int(row["on_hand"]) <= 14
        totals[row["sku"]] += int(row["on_hand"])
    assert totals == {"PROD-140871": 375, "PROD-175334": 268, "PROD-175338": 313}


def test_inventory_cutoff_accepts_both_endpoints_without_looking_ahead():
    observed = b"date,store,sku,demand\n2025-12-11,1,A,8\n"
    interval = {
        "Store": "1",
        "Product No": "A",
        "Start Date": "2025-12-10",
        "End Date": "2025-12-10",
        "Qty on hand": "5",
    }
    after = {**interval, "Start Date": "2025-12-11", "End Date": "2025-12-12", "Qty on hand": "3"}
    assert opening_stock([interval, after], observed) == b"store,sku,on_hand\n1,A,5\n"
    with pytest.raises(ValueError, match="Missing prior-day inventory"):
        opening_stock([after], observed)
    with pytest.raises(ValueError, match="one nonnegative"):
        opening_stock([interval, interval], observed)
    with pytest.raises(ValueError, match="one nonnegative"):
        opening_stock([{**interval, "Qty on hand": "-1"}], observed)
