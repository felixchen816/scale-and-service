"""Compare expansion economics with small, independently priced examples."""

import json
from copy import deepcopy
from decimal import Decimal

import pytest

from factory_twin.growth import expansion
from factory_twin.operations import BadData
from factory_twin.scale import evaluate


@pytest.fixture
def network():
    # Two independent depots. Each can make three of the six cases requested per day.
    return {
        "start_date": "2026-04-04",
        "days": 1,
        "currency": "EUR",
        "target_pct": 100,
        "depots": [{"dc": i, "daily_cost": "0.19", "holding": 0} for i in ("A", "B")],
        "supply": [
            {"dc": i, "sku": "Tea", "capacity": 3, "on_hand": 0, "unit_cost": 2} for i in ("A", "B")
        ],
        "lanes": [
            {"lane": i, "dc": i, "truck_cases": 50, "lead_days": 0, "truck_cost": 0, "drop_cost": 0}
            for i in ("A", "B")
        ],
        "outlets": [
            {
                "outlet": i,
                "lane": i,
                "sku": "Tea",
                "daily_cases": 6,
                "safety": 0,
                "on_hand": 0,
                "holding": 0,
            }
            for i in ("A", "B")
        ],
    }


def test_exact_revenue_threshold_and_replay(network):
    original = deepcopy(network)
    result = expansion(network, 100, Decimal("1.00"))
    assert network == original
    assert (result["days"], result["depots"], result["added_capacity"]) == (1, 2, 6)
    assert result["before"]["demand"] == result["after"]["demand"] == 12
    assert not result["before"]["eligible"] and result["after"]["eligible"]
    assert result["incremental_filled"] == 6
    assert result["incremental_cost_cents"] == 1400  # 6 × 200 plus 2 × 100
    assert result["break_even_cents"] == 234
    replay = evaluate(json.loads(json.dumps(result["data"])))
    assert result["after"] == next(p for p in replay["plans"] if p["id"] == replay["best_id"])
    assert result["data"]["depots"][0]["daily_cost"] == "1.19"
    assert result["data"]["outlets"] == network["outlets"]


def test_floor_per_source_and_fixed_charge_per_dc_per_day(network):
    network["days"] = "3"
    result = expansion(network, "50", "0.01")
    assert result["added_capacity"] == 2  # 2 × floor(3 × 50%).
    assert result["data"]["depots"][0]["daily_cost"] == "0.20"
    assert result["after"]["fixed_cents"] - result["before"]["fixed_cents"] == 6
    assert result["incremental_filled"] == 6
    assert result["incremental_cost_cents"] == 1206
    assert result["break_even_cents"] == 201


def test_no_extra_fill_and_inventory_adjustment(network):
    for outlet in network["outlets"]:
        outlet.update(daily_cases=5, safety=1)
    for source in network["supply"]:
        source["on_hand"] = 2
    result = expansion(network, 100, 0)
    assert result["incremental_filled"] == 0 and result["break_even_cents"] is None
    assert result["after"]["production_cents"] - result["before"]["production_cents"] == 400
    assert result["incremental_cost_cents"] == 0  # Two extra closing cases.


def test_small_change_that_adds_no_whole_capacity_still_costs_money(network):
    result = expansion(network, 1, "10")
    assert result["added_capacity"] == 0
    assert result["incremental_cost_cents"] == 2000
    assert result["break_even_cents"] is None


def test_lower_cost_at_larger_volume_requires_no_extra_revenue(network):
    for source in network["supply"]:
        source.update(tier_cases=5, tier_cost="0.50")
    result = expansion(network, 100, 0)
    assert result["incremental_filled"] == 6
    assert result["incremental_cost_cents"] == -600
    assert result["break_even_cents"] == 0


def test_upper_limits_and_expanded_input_caps(network):
    result = expansion(network, 300, "1000000.00")
    assert result["daily_cost_cents_per_dc"] == 100000000
    assert result["data"]["depots"][0]["daily_cost"] == "1000000.19"
    network["supply"][0]["capacity"] = 10_000_000
    with pytest.raises(BadData, match="expanded capacity"):
        expansion(network, 10, 0)
    network["supply"][0]["capacity"] = 3
    network["depots"][0]["daily_cost"] = 10_000_000
    with pytest.raises(BadData, match="expanded daily_cost"):
        expansion(network, 10, "0.01")


@pytest.mark.parametrize("percent", [True, 0, 301, "-1", "1.1", "1e2", None])
def test_bad_percent(network, percent):
    with pytest.raises(BadData, match="added_pct"):
        expansion(network, percent, 0)


@pytest.mark.parametrize("charge", [True, "-1", 1_000_001, "0.001", "1e3", None])
def test_bad_cost(network, charge):
    with pytest.raises(BadData, match="daily_cost"):
        expansion(network, 10, charge)
