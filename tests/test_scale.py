"""Replenishment ledgers and reproducible network workloads."""

import json
from copy import deepcopy

import pytest

from factory_twin.operations import BadData
from factory_twin.scale import evaluate


def chain(count, days):
    return {
        "version": 1,
        "start_date": "2026-01-01",
        "days": days,
        "currency": "USD",
        "target_pct": "97.50",
        "scale_pct": 125,
        "cadence_days": 5,
        "depots": [{"dc": f"DC{i}", "daily_cost": 200, "holding": "0.02"} for i in range(2)],
        "supply": [
            {
                "dc": f"DC{i}",
                "sku": sku,
                "capacity": 3 * count,
                "on_hand": 8 * count,
                "unit_cost": "2.00",
                "tier_cases": 2 * count,
                "tier_cost": "1.85",
            }
            for i in range(2)
            for sku in ("A", "B")
        ],
        "lanes": [
            {
                "lane": f"L{i}",
                "dc": f"DC{i % 2}",
                "lead_days": i % 3,
                "truck_cases": 120,
                "truck_cost": 200,
                "drop_cost": 3,
            }
            for i in range(12)
        ],
        "outlets": [
            {
                "outlet": f"O{i:04d}",
                "lane": f"L{i % 12}",
                "sku": sku,
                "daily_cases": 4 + i % 3,
                "on_hand": 12,
                "safety": 2,
                "holding": "0.04",
            }
            for i in range(count)
            for sku in ("A", "B")
        ],
        "demand": [
            {"outlet": f"O{i:04d}", "sku": "B", "date": "2026-01-10", "cases": 13}
            for i in range(count)
        ],
    }


if __name__ == "__main__":
    import resource
    import statistics
    import sys
    import time

    stores, days = map(int, sys.argv[1:])
    payload = chain(stores, days)
    samples = []
    for i in range(6):
        then = time.perf_counter_ns()
        encoded = json.dumps(evaluate(payload, "daily"), separators=(",", ":")).encode()
        samples.append((time.perf_counter_ns() - then) / 1e6)
        size = len(encoded)
        del encoded
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        f"{stores} stores × 2 SKUs × {days} days. Response {size} bytes. "
        f"Warm median {statistics.median(samples[1:]):.2f} ms, max {max(samples[1:]):.2f} ms. "
        f"Peak RSS {rss / (1024**2 if sys.platform == 'darwin' else 1024):.2f} MiB."
    )


@pytest.fixture
def small():
    return {
        "start_date": "2026-01-01",
        "days": 3,
        "currency": "USD",
        "scale_pct": 100,
        "target_pct": 95,
        "cadence_days": 3,
        "depots": [{"dc": "D", "daily_cost": 10, "holding": "0.03"}],
        "supply": [{"dc": "D", "sku": "S", "capacity": 10, "on_hand": 0, "unit_cost": 2}],
        "lanes": [
            {
                "lane": "A",
                "dc": "D",
                "lead_days": 0,
                "truck_cases": 10,
                "truck_cost": 5,
                "drop_cost": 1,
            }
        ],
        "outlets": [
            {
                "outlet": key,
                "lane": "A",
                "sku": "S",
                "on_hand": 0,
                "safety": 0,
                "holding": "0.02",
                "daily_cases": 3,
            }
            for key in ("O1", "O2")
        ],
    }


def plan(result, key):
    return next(row for row in result["plans"] if row["id"] == key)


def test_dedicated_and_pooled_daily_same_cases_and_only_truck_charge_changes(small):
    original = deepcopy(small)
    result = evaluate(small)
    assert result["best_id"] == result["selected"] == "daily"
    assert result["feasible"]
    baseline = plan(result, "dedicated")
    pooled = plan(result, "daily")
    assert baseline["filled"] == pooled["filled"] == 18
    assert (baseline["trucks"], pooled["trucks"]) == (6, 3)
    assert (baseline["load_pct"], pooled["load_pct"]) == (30, 60)
    assert baseline["total_cents"] == 10200
    assert pooled["total_cents"] == pooled["adjusted_total_cents"] == 8700
    assert pooled["trucks_saved"] == 3 and pooled["truck_savings_cents"] == 1500
    assert pooled["drops"] == baseline["drops"] == 6
    assert pooled["production_cents"] == 3600
    assert pooled["fixed_cents"] == 3000
    assert pooled["cost_per_case_cents"] == pytest.approx(8700 / 18)
    assert len(result["loads"]) == 3
    assert len(result["manifest"]) == 6
    assert result == json.loads(json.dumps(evaluate(small)))
    assert small == original


def test_threshold_picks_different_cadence_without_rounding_fill(small):
    # For 2-day cycles the first truck can cover only ten of the first twelve cases.
    # The next six cases ship on day three. Exact fill is 16 / 18.
    report = evaluate({**small, "target_pct": "88.88"})
    assert report["best_id"] == "pool-2"
    assert plan(report, "pool-2")["total_cents"] == 7608
    assert [r["lost"] for r in report["timeline"]] == [0, 2, 0]
    assert len(report["stockouts"]) == 2
    assert {s["first_stockout"] for s in report["stores"]} == {"2026-01-02"}
    result = evaluate({**small, "target_pct": "88.89"}, "pool-2")
    assert result["best_id"] == "daily" and result["selected"] == "pool-2"
    assert not plan(result, "pool-2")["eligible"]


def test_lead_days_use_opening_stock_then_arrivals_no_backlog(small):
    small["outlets"] = small["outlets"][:1]
    small["outlets"][0].update(on_hand=4, safety=2)
    small["days"] = 5
    small["lanes"][0]["lead_days"] = 2
    result = evaluate(small, "daily")
    daily = plan(result, "daily")
    assert [day["shipped"] for day in result["timeline"]] == [5, 3, 3, 0, 0]
    assert [day["received"] for day in result["timeline"]] == [0, 0, 5, 3, 3]
    assert [day["store_stock"] for day in result["timeline"]] == [1, 0, 2, 2, 2]
    assert [day["in_transit"] for day in result["timeline"]] == [5, 8, 6, 3, 0]
    assert [day["lost"] for day in result["timeline"]] == [0, 2, 0, 0, 0]
    assert daily["holding_cents"] == 14
    assert daily["inventory_change"] == -2 and daily["inventory_adjustment_cents"] == 400
    assert result["manifest"][0]["arrival"] == "2026-01-03"
    assert daily["lost"] == 2 and daily["affected_outlets"] == 1
    assert not result["feasible"]


def test_finite_dispatch_prebuild_daily_tiers_and_holding(small):
    small["days"] = 4
    small["outlets"] = small["outlets"][:1]
    small["supply"][0].update(capacity=4, on_hand=2, tier_cases=4, tier_cost=1)
    result = evaluate(small, "pool-2")
    row = plan(result, "pool-2")
    assert [r["made"] for r in result["production"]] == [4, 2, 4, 0]
    assert [r["shipped"] for r in result["production"]] == [6, 0, 6, 0]
    assert [r["closing"] for r in result["production"]] == [0, 2, 0, 0]
    assert [r["tier"] for r in result["production"]] == [True, False, True, False]
    assert row["production_cents"] == 1200 and row["tier_cases"] == 8
    assert row["consumed_cents"] == 1600 and row["adjusted_total_cents"] == row["total_cents"] + 400
    assert row["store_holding_cents"] == 12 and row["dc_holding_cents"] == 6


def test_weighted_average_adjustment_excludes_closing_stock_and_uses_opening_value(small):
    small["days"] = 1
    small["outlets"] = small["outlets"][:1]
    small["outlets"][0].update(on_hand=1, safety=1)
    small["supply"][0].update(tier_cases=3, tier_cost=1)
    # 1 opening case at $2, 3 new at $1. 3 sold, 1 held. Weighted average $1.25.
    result = evaluate(small)
    for row in result["plans"]:
        assert row["production_cents"] == 300
        assert row["opening_value_cents"] == 200 and row["ending_value_cents"] == 125
        assert row["inventory_change"] == 0 and row["inventory_adjustment_cents"] == 75
        assert row["consumed_cents"] == 375
        assert row["cost_per_case_cents"] == pytest.approx((row["total_cents"] + 75) / 3)


def test_demand_before_safety_and_deterministic_rationing(small):
    small["days"] = 1
    small["supply"][0]["capacity"] = 3
    small["outlets"][0].update(safety=40, daily_cases=1)
    small["outlets"][1].update(daily_cases=4)
    result = evaluate(small, "daily")
    assert [(r["requested"], r["cases"]) for r in result["manifest"]] == [(41, 1), (4, 2)]
    assert plan(result, "daily")["filled"] == 3
    assert not result["feasible"]
    small["outlets"].reverse()
    assert evaluate(small, "daily") == result
    small["outlets"][1].update(daily_cases=4)
    tied = evaluate(small, "daily")
    assert [(r["outlet"], r["cases"]) for r in tied["manifest"]] == [("O1", 2), ("O2", 1)]


def test_multiple_skus_use_one_drop_and_can_split_over_multiple_trucks(small):
    small["days"] = 1
    small["supply"].append({**small["supply"][0], "sku": "T"})
    small["outlets"] += [{**row, "sku": "T"} for row in small["outlets"]]
    pooled = evaluate(small, "daily")
    row = plan(pooled, "daily")
    assert row["shipped"] == 12 and row["trucks"] == 2 and row["drops"] == 2
    assert row["drop_cents"] == 200 and row["fixed_cents"] == 1000
    assert pooled["manifest"][-1]["first_truck"] == 1
    assert pooled["manifest"][-1]["last_truck"] == 2
    small["lanes"][0]["truck_cases"] = 12
    pooled = evaluate(small, "daily")
    assert plan(pooled, "daily")["trucks"] == 1
    assert plan(pooled, "dedicated")["trucks"] == 2


def test_different_lanes_and_depots_never_consolidate_or_share_stock(small):
    small["days"] = 1
    small["depots"].append({**small["depots"][0], "dc": "D2"})
    small["supply"].append({**small["supply"][0], "dc": "D2", "capacity": 1})
    small["lanes"].append({**small["lanes"][0], "lane": "B", "dc": "D2"})
    small["outlets"][1]["lane"] = "B"
    result = evaluate(small, "daily")
    daily = plan(result, "daily")
    assert daily["trucks"] == 2 and daily["trucks_saved"] == 0
    assert daily["filled"] == 4 and daily["fixed_cents"] == 2000
    assert [(r["dc"], r["cases"]) for r in result["loads"]] == [("D", 3), ("D2", 1)]


def test_dated_demand_overrides_and_fractional_scaling(small):
    small["outlets"] = small["outlets"][:1]
    small.update(
        days=4,
        scale_pct=50,
        cadence_days=6,
        demand=[
            {"outlet": "O1", "sku": "S", "date": "2026-01-02", "cases": 0},
            {"outlet": "O1", "sku": "S", "date": "2026-01-03", "cases": 7},
        ],
    )
    report = evaluate(small, "pool-6")
    assert [row["demand"] for row in report["timeline"]] == [2, 0, 3, 2]
    assert [level["scale_pct"] for level in report["volume"]] == [50, 100, 150, 200]
    assert [level["demand"] for level in report["volume"]] == [7, 13, 20, 26]
    assert plan(report, "pool-6")["cadence_days"] == 6
    assert len(evaluate({**small, "scale_pct": 175})["volume"]) == 5


def test_no_supply_and_no_demand_have_no_false_unit_cost(small):
    small["supply"][0]["capacity"] = 0
    report = evaluate(small)
    assert not report["feasible"]
    assert all(row["lost"] == 18 for row in report["plans"])
    assert all(row["cost_per_case_cents"] is None for row in report["plans"])
    assert all(row["first_truck"] is None for row in report["manifest"])
    for outlet in small["outlets"]:
        outlet["daily_cases"] = 0
    empty = evaluate(small)
    assert not empty["feasible"]
    assert plan(empty, "daily")["fill_pct"] is None
    assert empty["manifest"] == []


def test_detailed_daily_reconciliation_across_leads(small):
    data = chain(36, 21)
    for key in ("dedicated", "daily", "pool-2", "pool-3", "pool-5", "pool-7"):
        report = evaluate(data, key)
        row = plan(report, key)
        assert row["made"] == sum(p["made"] for p in report["production"])
        assert row["shipped"] == sum(m["cases"] for m in report["manifest"])
        assert row["lost"] == sum(m["lost"] for m in report["stockouts"])
        assert row["drops"] == sum(load["drops"] for load in report["loads"])
        assert row["truck_cents"] == sum(load["truck_cents"] for load in report["loads"])
        assert row["consumed_cents"] == row["production_cents"] + row["inventory_adjustment_cents"]
        assert row["adjusted_total_cents"] == sum(
            row[k + "_cents"] for k in ("consumed", "fixed", "holding", "truck", "drop")
        )
        assert all(r["cases"] <= r["truck_capacity"] for r in report["loads"])
        assert all(0 <= r["made"] <= r["capacity"] for r in report["production"])
        assert all(r["filled"] + r["lost"] == r["demand"] for r in report["timeline"])
        assert report["timeline"][-1]["in_transit"] == 0


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("days", 0),
        ("days", 91),
        ("days", True),
        ("days", "1.5"),
        ("currency", "BTC"),
        ("scale_pct", 501),
        ("target_pct", 101),
        ("cadence_days", 1),
        ("unknown", 1),
        ("version", 2),
        ("start_date", "2026-02-29"),
    ],
)
def test_bad_settings(small, field, bad):
    with pytest.raises(BadData):
        evaluate({**small, field: bad})


@pytest.mark.parametrize(
    ("table", "mutation"),
    [
        ("depots", {"daily_cost": "-1"}),
        ("depots", {"holding": "1.001"}),
        ("lanes", {"truck_cases": 0}),
        ("lanes", {"lead_days": 15}),
        ("lanes", {"dc": "other"}),
        ("supply", {"tier_cases": 1}),
        ("supply", {"tier_cases": 3, "tier_cost": 4}),
        ("outlets", {"lane": "none"}),
        ("outlets", {"sku": "none"}),
        ("outlets", {"on_hand": True}),
    ],
)
def test_bad_rows(small, table, mutation):
    small[table][0].update(mutation)
    with pytest.raises(BadData, match=table):
        evaluate(small)


def test_reject_ambiguous_dates_unbounded_work_and_stale_selection(small):
    with pytest.raises(BadData, match="60,000"):
        evaluate(chain(1000, 30))
    with pytest.raises(BadData, match="plan"):
        evaluate(small, "pool-4")
    row = {"outlet": "O1", "sku": "S", "date": "2026-01-01", "cases": 2}
    with pytest.raises(BadData, match="duplicate"):
        evaluate({**small, "demand": [row, row]})
    with pytest.raises(BadData, match="window"):
        evaluate({**small, "demand": [{**row, "date": "2026-01-10"}]})
