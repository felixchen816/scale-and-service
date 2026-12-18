"""HTTP boundary checks for the store network, ledgers and editable workspaces."""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

import pytest
from httpx import ASGITransport, AsyncClient

from factory_twin.operations import NETWORK_TABLES, fingerprint
from factory_twin.web import app

pytestmark = pytest.mark.anyio
ROOT = "/api/ops"


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as session:
        yield session


async def _preset(client, name):
    response = await client.get(f"{ROOT}/networks/{name}")
    assert response.status_code == 200
    return response.json()


async def _run(client, data, selected=""):
    response = await client.post(f"{ROOT}/network", json=data, params={"selected": selected})
    assert response.status_code == 200, response.text[:300]
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert result["fingerprint"] == fingerprint(data)
    assert result["selected"] == (selected or result["best_id"])
    return result


def _check_cost_and_fill(plan, target):
    cost = sum(plan[key] for key in ("fixed_cents", "holding_cents", "truck_cents", "drop_cents"))
    assert plan["total_cents"] == cost + plan["production_cents"]
    assert plan["adjusted_total_cents"] == cost + plan["consumed_cents"]
    assert (
        plan["inventory_adjustment_cents"]
        == plan["opening_value_cents"] - plan["ending_value_cents"]
    )
    assert plan["adjusted_total_cents"] == plan["total_cents"] + plan["inventory_adjustment_cents"]
    assert plan["demand"] == plan["filled"] + plan["lost"]
    fill = Fraction(100 * plan["filled"], plan["demand"])
    assert plan["fill_pct"] == pytest.approx(float(fill))
    assert plan["eligible"] == (fill >= Decimal(str(target)))
    assert plan["cost_per_case_cents"] == pytest.approx(
        plan["adjusted_total_cents"] / plan["filled"]
    )
    assert plan["opening_dc"] + plan["made"] == plan["shipped"] + plan["ending_dc"]
    assert plan["opening_store"] + plan["shipped"] == plan["filled"] + plan["ending_store"]


def _check_ledger(result, data):
    plan = next(p for p in result["plans"] if p["id"] == result["selected"])
    days = [
        (date.fromisoformat(data["start_date"]) + timedelta(days=n)).isoformat()
        for n in range(data["days"])
    ]
    assert [row["date"] for row in result["timeline"]] == days
    assert len(result["stores"]) == len(data["outlets"])
    assert len(result["production"]) == len(data["supply"]) * data["days"]
    assert (
        sum(row["unit_cents"] * row["made"] for row in result["production"])
        == plan["production_cents"]
    )
    for row in result["production"]:
        assert 0 <= row["made"] <= row["capacity"]
        assert row["opening"] + row["made"] == row["closing"] + row["shipped"]
    for key in ("trucks", "drops", "truck_cents", "drop_cents"):
        assert sum(row[key] for row in result["loads"]) == plan[key]
    for key in ("demand", "filled", "lost", "ending_store"):
        assert sum(row[key] for row in result["stores"]) == plan[key]
    assert sum(row["lost"] for row in result["stockouts"]) == plan["lost"]
    assert len({row["outlet"] for row in result["stockouts"]}) == plan["affected_outlets"]

    shipped, received, lanes = Counter(), Counter(), Counter()
    for row in result["manifest"]:
        assert 0 <= row["cases"] <= row["requested"]
        shipped[row["date"]] += row["cases"]
        received[row["arrival"]] += row["cases"]
        lanes[row["date"], row["lane"]] += row["cases"]
    for row in result["loads"]:
        assert lanes[row["date"], row["lane"]] == row["cases"] <= row["truck_capacity"]
    assert sum(shipped.values()) == plan["shipped"]
    stock = plan["opening_dc"] + plan["opening_store"]
    transit = 0
    for row in result["timeline"]:
        assert row["shipped"] == shipped[row["date"]]
        assert row["received"] == received[row["date"]]
        assert row["filled"] + row["lost"] == row["demand"]
        transit += row["shipped"] - row["received"]
        stock += row["made"] - row["filled"]
        assert transit == row["in_transit"] >= 0
        assert stock == row["dc_stock"] + row["store_stock"] + transit
    assert transit == 0


@pytest.mark.parametrize(("name", "stores"), [("tea", 120), ("kitchen", 240), ("retail", 500)])
async def test_chain_presets_compare_volume_cost_and_service(client, name, stores):
    data = await _preset(client, name)
    assert len({s["outlet"] for s in data["outlets"]}) == stores
    result = await _run(client, data)
    policies = {plan["id"]: plan for plan in result["plans"]}
    assert set(policies) == {"dedicated", "daily", "pool-2", "pool-3", "pool-4", "pool-7"}
    assert len({p["demand"] for p in policies.values()}) == 1
    for plan in [*result["plans"], *result["volume"]]:
        _check_cost_and_fill(plan, data["target_pct"])
    _check_ledger(result, data)

    # Daily pooling isolates the effect of sharing trucks, without changing service.
    dedicated, daily = policies["dedicated"], policies["daily"]
    assert dedicated["filled"] == daily["filled"]
    assert dedicated["trucks"] - daily["trucks"] == daily["trucks_saved"] > 0
    assert dedicated["total_cents"] - daily["total_cents"] == daily["truck_savings_cents"] > 0
    feasible = [p for p in policies.values() if p["eligible"]]
    best = min(feasible, key=lambda p: Fraction(p["adjusted_total_cents"], p["filled"]))
    assert result["feasible"] and result["best_id"] == best["id"]
    assert not min(policies.values(), key=lambda p: p["total_cents"])["eligible"]
    volume = {p["scale_pct"]: p for p in result["volume"]}
    assert volume[100]["id"] == best["id"]
    assert volume[150]["lost"] > best["lost"] and not volume[150]["eligible"]


async def test_recorded_sales_keep_observed_demand(client):
    data = await _preset(client, "sales")
    assert len({s["outlet"] for s in data["outlets"]}) == 40
    assert len({s["sku"] for s in data["outlets"]}) == 3
    assert len(data["outlets"]) == 40 * 3
    assert sum(int(row["cases"]) for row in data["demand"]) == 833
    result = await _run(client, data)
    assert all(p["demand"] == 833 for p in result["plans"])
    _check_ledger(result, data)


async def test_selection_changes_ledger_without_changing_ranking(client):
    data = await _preset(client, "tea")
    data.update(scale_pct=150, cadence_days=6, target_pct="98.25")
    result = await _run(client, data)
    assert not result["feasible"]
    assert result["target_pct"] == 98.25
    best = next(p for p in result["plans"] if p["id"] == result["best_id"])
    assert best["lost"] == min(p["lost"] for p in result["plans"])
    assert "pool-6" in {p["id"] for p in result["plans"]}
    for policy in result["plans"]:
        selected = await _run(client, data, policy["id"])
        assert selected["plans"] == result["plans"]
        assert selected["best_id"] == result["best_id"]
        _check_ledger(selected, data)


async def test_json_and_workbook_restore_long_identifiers_and_cents(client):
    data = await _preset(client, "tea")
    # Adjacent IDs alias under IEEE 754. They must come back as distinct strings.
    ids = {"Store-0001": 2**53, "Store-0002": 2**53 + 1, "Store-0003": "000001"}
    for row in data["outlets"] + data["demand"]:
        row["outlet"] = ids.get(row["outlet"], row["outlet"])
    data["lanes"][0]["truck_cost"] = "142.07"
    before = await _run(client, data)
    imported = await client.post(f"{ROOT}/network-json", json=data)
    assert imported.status_code == 200
    exported = await client.post(f"{ROOT}/network-workbook", json=data)
    assert exported.status_code == 200
    assert "spreadsheetml.sheet" in exported.headers["content-type"]
    assert "network-workbook.xlsx" in exported.headers["content-disposition"]
    sheet = await client.post(f"{ROOT}/sheet?sheet=outlets", content=exported.content)
    assert sheet.json()["sheets"] == ["settings", *NETWORK_TABLES]
    reopened = await client.post(f"{ROOT}/read-network", content=exported.content)
    assert reopened.status_code == 200
    for restored in [imported.json(), reopened.json()]:
        for table in ("outlets", "demand"):
            assert set(map(str, ids.values())) <= {r["outlet"] for r in restored[table]}
        assert restored["lanes"][0]["truck_cost"] == "142.07"
        after = await _run(client, restored)
        for key in ("plans", "best_id", "production", "manifest", "timeline"):
            assert after[key] == before[key]


async def test_network_specific_request_errors(client):
    assert (await client.get(f"{ROOT}/networks/unknown")).status_code == 422
    assert (await client.post(f"{ROOT}/network", content=b"{}")).status_code == 415
    assert (await client.post(f"{ROOT}/read-network", content=b"no workbook")).status_code == 422
    data = await _preset(client, "tea")
    assert (await client.post(f"{ROOT}/network?selected=unknown", json=data)).status_code == 422
    data["outlets"][0]["lane"] = "private lane name"
    for endpoint in ("network", "network-json", "network-workbook"):
        response = await client.post(f"{ROOT}/{endpoint}", json=data)
        assert response.status_code == 422
        assert "outlets row 2" in response.text and "private lane name" not in response.text


async def test_growth_zero_loss_target_and_replayable_ids(client):
    data = await _preset(client, "tea")
    data.update(target_pct=100, scale_pct=150)
    for row in data["outlets"] + data["demand"]:
        if row["outlet"] == "Store-0001":
            row["outlet"] = 2**53 + 1
    response = await client.post(
        f"{ROOT}/expansion", json={"data": data, "added_pct": 50, "daily_cost": "250.00"}
    )
    assert response.status_code == 200
    g = response.json()
    assert g["incremental_filled"] == 6229
    assert g["break_even_cents"] == 1431
    assert g["data"]["outlets"][0]["outlet"] == str(2**53 + 1)
    replay = await _run(client, g["data"])
    assert g["after"] in replay["plans"]
    assert g["after"]["lost"] == 0


async def test_store_density_holds_facility_capacity_fixed(client):
    data = await _preset(client, "tea?count=180")
    assert data["supply"] == (await _preset(client, "tea"))["supply"]
    assert len({x["outlet"] for x in data["outlets"]}) == 180
    result = await _run(client, data)
    assert min(p["lost"] for p in result["plans"]) == 5484
    for key in ("tea?count=0", "retail?count=1001", "sales?count=30"):
        assert (await client.get(f"{ROOT}/networks/{key}")).status_code == 422


async def test_identifier_amplification_guard(client):
    data = await _preset(client, "tea?count=300")
    data["days"] = 90
    for row in data["outlets"]:
        row["outlet"] += "工" * 100
    data["demand"] = []
    response = await client.post(f"{ROOT}/network", json=data)
    assert response.status_code == 422
    assert "Shorten codes" in response.text


async def test_exact_dispatch_identifiers_and_missing_selector(client):
    data = (await client.get(f"{ROOT}/schema")).json()["example"]
    data["orders"][0]["id"] = -(2**53 + 1)
    result = await client.post(f"{ROOT}/read-json", json=data)
    assert result.json()["orders"][0]["id"] == str(-(2**53 + 1))
    response = await client.post(f"{ROOT}/offers", json={**data, "order": "   "})
    assert response.status_code == 422
    data["actuals"] = [{"id": -(2**53 + 1), "ready": "2000-01-01T10:00"}]
    assert (await client.post(f"{ROOT}/dispatch", json=data)).status_code == 422


async def test_daily_store_stock_card(client):
    data = await _preset(client, "tea")
    run = await _run(client, data)
    x = run["stockouts"][0]
    focus = {"outlet": x["outlet"], "sku": x["sku"]}
    summary = next(s for s in run["stores"] if all(s[k] == v for k, v in focus.items()))
    url = f"{ROOT}/stock-card?selected={run['best_id']}"
    response = await client.post(url, json={**data, **focus})
    rows = response.json()["rows"]
    assert len(rows) == data["days"]
    assert sum(r["lost"] for r in rows) == summary["lost"] > 0
    assert sum(r["holding_cents"] for r in rows) == summary["holding_cents"]
    for i, r in enumerate(rows):
        if i:
            assert r["opening"] == rows[i - 1]["closing"]
        assert r["opening"] + r["received"] == r["filled"] + r["closing"]
    assert (await client.post(url, json={**data, **focus, "sku": "missing"})).status_code == 422
