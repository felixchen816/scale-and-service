"""Hand-derived shipment oracle, decision boundaries and public result parity."""

import csv
from io import StringIO

import pytest
from httpx import ASGITransport, AsyncClient

from factory_twin.inputs import example, parse_scenario
from factory_twin.planning import compare
from factory_twin.web import _render, app


def test_independent_four_choice_ledger():
    result = compare(example("teaching"))
    baseline, parallel = result.runs
    assert [j.finish for j in baseline.jobs] == [6, 9, 12]
    assert [j.finish for j in parallel.jobs] == [6, 8, 10]
    assert baseline.bottleneck_machine == "Press"
    assert parallel.bottleneck_machine == "Inspection"
    assert parallel.diff == {"Press.parallel_units": {"before": 1, "after": 2}}
    assert not baseline.diff

    # Ready, first usable pickup, arrival, capacity, freight, total, on time.
    ledger = [
        (12, 20, 25, 0, 4000, 4000, 0),
        (12, 13, 15, 0, 10000, 10000, 1),
        (10, 10, 15, 3500, 4000, 7500, 1),
        (10, 13, 15, 3500, 10000, 13500, 1),
    ]
    assert [
        (
            p.shipments[0].ready,
            p.shipments[0].pickup,
            p.shipments[0].arrival,
            p.capacity_cents,
            p.freight_cents,
            p.total_cents,
            p.on_time,
        )
        for p in result.plans
    ] == ledger
    assert result.plans[0].late_minutes == 10
    assert result.best_id == "P03" and result.baseline_id == "P01"
    assert result.difference_cents == 2500 and result.alternative_id == "P02"
    assert result.break_even_cents == 6000
    assert result.plans[2].extra_cents_per_gain == 3500
    assert result.plans[0].extra_cents_per_gain is None
    assert [(s["pickup"], s["id"]) for s in result.sensitivity] == [
        (9, "P02"),
        (10, "P03"),
        (11, "P02"),
    ]


def test_flip_restore_and_penny_sides_of_tie():
    s = example("teaching")
    s.services[0].pickups[0] = 9
    early = compare(s)
    assert early.best_id == "P02"
    assert "missing the Standard pickup at 9" in early.explanation
    s.services[0].pickups[0] = 10
    s.changes[0].cents = 6000
    tie = compare(s)
    assert tie.best_id == "P02"
    assert tie.tied_ids == ["P02", "P03"]
    assert tie.difference_cents == 0
    s.changes[0].cents = 5999
    assert compare(s).best_id == "P03"
    s.changes[0].cents = 6001
    assert compare(s).best_id == "P02"


def test_unavailable_express_no_free_shipment_or_gain():
    s = example("teaching")
    s.services[1].pickups = [9]
    r = compare(s)
    assert r.best_id == "P03" and r.break_even_cents is None
    for p in (r.plans[1], r.plans[3]):
        assert p.total_cents is None and p.freight_cents is None
        assert p.open_orders == 1 and p.on_time == 0 and not p.feasible
        assert p.shipments[0].status == "Unserved"
        assert p.extra_cents_per_gain is None
    s.services[0].pickups = []
    r = compare(s)
    assert r.best_id is None and len(r.nearest_ids) == 3
    assert all(p.open_orders == 1 for p in r.plans)
    assert "No feasible plan" in _render("results", r)


def test_late_final_unit_and_packing():
    s = example("teaching")
    s.orders[0].release = 0.001
    r = compare(s)
    assert r.plans[2].shipments[0].ready == 10.001
    assert r.plans[2].shipments[0].pickup == 20
    assert r.best_id == "P02"
    s.orders[0].pack = 3
    r = compare(s)
    assert r.best_id is None
    assert all(not p.feasible for p in r.plans)
    assert r.nearest_ids[0] == "P01"


def test_partial_order_at_horizon_and_future_projection():
    s = example("teaching")
    s.minutes = 10
    r = compare(s)
    partial = r.plans[0].shipments[0]
    assert partial.finish is None and partial.status == "Pending"
    assert r.runs[0].total_wip == 1
    assert r.plans[0].total_cents is None
    projected = r.plans[2].shipments[0]
    assert projected.promise_beyond_horizon and projected.arrival_beyond_horizon
    assert projected.status == "On time" and projected.finish == s.minutes
    assert r.plans[2].extra_cents_per_gain is None
    assert "Promise beyond shift" in _render("results", r)


def test_empty_orders_and_empty_eligibility():
    s = example("teaching")
    s.orders[0].services = []
    s.services = []
    r = compare(s)
    assert all(p.total_cents is None for p in r.plans)
    assert "Unserved" in _render("results", r)
    s.orders = []
    empty = compare(s)
    assert empty.best_id is None and empty.nearest_ids == []
    assert all(p.order_count == p.on_time == p.open_orders == 0 for p in empty.plans)
    assert all(run.total_wip == run.completed == 0 for run in empty.runs)
    assert "No orders" in _render("results", empty)


def test_fractional_packing_and_transit_equality():
    s = example("teaching")
    s.orders[0].pack = 0.1
    s.services[0].pickups[0] = 10.1
    s.services[0].transit = 4.9
    r = compare(s)
    assert r.best_id == "P03"
    assert r.plans[2].shipments[0].arrival == 15


def test_synthetic_shift_and_cost_reconciliation():
    s = example("shift")
    payload = s.model_dump_json()
    r = compare(s)
    assert r == compare(parse_scenario(payload.encode()))
    assert s.model_dump_json() == payload
    assert len(r.plans) == 3 * 2**4
    late = r.plans[0].shipments[2]
    assert (late.id, late.finish, late.ready, late.pickup, late.arrival, late.late_minutes) == (
        "PO-509",
        112.5,
        120.5,
        150,
        182,
        22,
    )
    best = next(p for p in r.plans if p.id == r.best_id)
    assert best.run == 2 and best.total_cents == 38900
    assert [item.service for item in best.shipments] == ["Ground", "Direct", "Ground", "Ground"]
    assert best.shipments[2].arrival == 152
    assert best.extra_cents_per_gain == 6450
    for plan in r.plans:
        assert plan.order_count == 4 and len({item.id for item in plan.shipments}) == 4
        assert plan.total_cents == (
            sum(item.freight_cents for item in plan.shipments) + r.runs[plan.run].capacity_cents
        )
        assert plan.feasible == (plan.on_time == 4)
    for run in r.runs:
        assert run.completed + run.total_wip == len(run.jobs) == 38


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize("name", ["teaching", "shift"])
async def test_home_simulation_compare_csv_and_memo(name):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        scenario = (await client.get("/api/examples/" + name)).json()
        assert scenario in (await client.get("/api/schema")).json()["examples"]
        result = (await client.post("/api/compare", json=scenario)).json()
        simulation = (await client.post("/api/simulate", json=scenario)).json()
        assert simulation["runs"] == result["runs"][:1]
        assert simulation["plans"] == [p for p in result["plans"] if p["run"] == 0]
        assert result == (await client.post("/export/results", json=scenario)).json()
        view = (await client.post("/view", json=scenario)).text
        if name == "teaching":
            assert view in (await client.get("/lab")).text
            assert "Back to shipping planner" in (await client.get("/factory")).text
        memo = (await client.post("/export/memo", json=scenario)).text
        assert "Scale &amp; Service · Decision memo" in memo
        assert result["fingerprint"] in memo
        costs = list(
            csv.DictReader(StringIO((await client.post("/export/costs", json=scenario)).text))
        )
        orders = list(
            csv.DictReader(StringIO((await client.post("/export/orders", json=scenario)).text))
        )
        for plan, row in zip(result["plans"], costs, strict=True):
            assert row["sha256"] == result["fingerprint"]
            assert row["plan"] == plan["id"] and int(row["total_cents"]) == plan["total_cents"]
            assert f'data-total="{plan["total_cents"]}"' in view
            charges = [int(o["freight_cents"]) for o in orders if o["plan"] == plan["id"]]
            assert sum(charges) == plan["freight_cents"]
            if plan["id"] == result["best_id"]:
                assert plan["label"] in memo and plan["label"] in view
                assert row["recommended"] == "True"
