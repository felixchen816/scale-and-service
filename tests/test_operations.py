"""Integration boundaries for dated work orders, shipment quotes and historical audits."""

import csv
import io
import json
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import anyio
import pytest
from httpx import ASGITransport, AsyncClient

from factory_twin import operations as ops
from factory_twin import operations_web as api
from factory_twin.web import app, slots

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as session:
        yield session


@pytest.fixture
def example():
    return api.example_plan()


@pytest.fixture
def packed():
    # Text IDs must survive imports and joins verbatim.
    return {
        "version": 2,
        "currency": "EUR",
        "timezone": "Europe/Paris",
        "as_of": "2026-12-01T08:00",
        "horizon": "2026-12-01T09:00",
        "orders": [
            {
                "id": "001",
                "lane": "Metro",
                "quantity": "10",
                "ready": "2026-12-01T08:02",
                "promise": "2026-12-01T10:00",
            },
            {
                "id": "1",
                "lane": "Metro",
                "quantity": "2",
                "ready": "2026-12-01T08:03",
                "promise": "2026-12-01T10:30",
            },
        ],
        "quotes": [
            {
                "lane": "Metro",
                "service": "Road",
                "cutoff": "2026-12-01T08:10",
                "departure": "2026-12-01T08:30",
                "transit_min": "90",
                "price": "36.42",
            }
        ],
    }


async def _post(client, task, data, **params):
    response = await client.post(f"/api/ops/{task}", json=data, params=params)
    assert response.status_code == 200, response.text[:300]
    assert response.headers["cache-control"] == "no-store"
    return response.json()


async def _csv(client, kind, payload, selected=""):
    response = await client.post(f"/api/ops/{kind}", json=payload, params={"selected": selected})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert f"{kind}.csv" in response.headers["content-disposition"]
    rows = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline=""))
    assert len(set(rows.fieldnames)) == len(rows.fieldnames)
    return list(rows)


async def test_schema_production_source_to_dispatch(client):
    response = await client.get("/api/ops/schema")
    assert response.status_code == 200
    schema = response.json()
    assert schema["version"] == 2 and schema["limits"]["orders"] == 2000
    assert len(schema["production_sample"]) == len(schema["delivery_sample"]) == 2
    measured = await _post(client, "production", {})
    assert measured["source"] == "production"
    assert measured["overall"]["accepted"] == 59
    assert [g["holdout_samples"] for g in measured["groups"]] == [8, 4]
    expected = {g["sku"]: f"{g['p50_seconds']:.3f}" for g in measured["groups"]}
    assert expected == {"3L": "11.873", "5L": "16.969"}
    case = schema["example"]
    assert {route["sku"]: route["unit_sec"] for route in case["routes"]} == expected
    assert ops.normalize(case)["routes"][0]["unit"] == Decimal("11.873")

    result = await _post(client, "dispatch", case)
    assert result["best_id"] == result["selected"] == "edd"
    assert result["feasible"] and result["currency"] == "USD"
    assert result["fingerprint"] == ops.fingerprint(case)
    assert [(p["id"], p["on_time"], p["total_cents"]) for p in result["plans"]] == [
        ("requested", 11, 92100),
        ("fifo", 13, 115100),
        ("edd", 14, 103600),
        ("fifo-1", 14, 123100),
        ("edd-1", 14, 123100),
    ]
    assert result["plans"][2]["changed"] == 1
    assert result["plans"][0]["late_seconds"] == 14_400
    assert (await _post(client, "dispatch", json.loads(json.dumps(case)))) == result

    compact = await _post(client, "dispatch", case, selected="fifo-1", compact=True)
    assert compact["best_id"] == "edd" and compact["selected"] == "fifo-1"
    for plan, full in zip(compact["plans"], result["plans"], strict=True):
        if plan["id"] in {"requested", "fifo-1"}:
            assert plan == full
        else:
            assert plan == {k: v for k, v in full.items() if k != "orders"}


async def test_published_delivery_aggregation_and_cutoff(client):
    history = await _post(client, "deliveries", {})
    assert history["source"] == "deliveries"
    assert history["input_rows"] == 10324
    assert history["unique_ids"] == 7030
    assert history["overall"]["eligible"] == 7020
    assert history["overall"]["late"] == 798
    assert history["overall"]["freight_cents"] == 6876512767
    earlier = await _post(client, "deliveries", {"as_of": "2014-05-15"})
    assert earlier["overall"]["eligible"] == 5863
    assert earlier["overall"]["overdue"] == 11
    assert earlier["fingerprint"] != history["fingerprint"]
    assert all(row["delivered"] <= "2014-05-15" for row in earlier["shipments"])


async def test_custom_source_rows_replace_samples_and_preserve_coverage(client):
    row = {
        "batch_id": "042",
        "sku": "A",
        "station": "Fill",
        "quantity": "20",
        "start": "2026-02-01T10:00Z",
        "end": "2026-02-01T10:02Z",
    }
    production = await _post(
        client,
        "production",
        {"as_of": "2026-02-01T10:02Z", "rows": [row, row, {**row, "end": "2026-02-01T11:00Z"}]},
    )
    assert production["source"] == "import"
    assert production["overall"]["accepted"] == 1
    assert production["groups"][0]["p50_seconds"] == 6
    assert [e["row"] for e in production["exceptions"]] == [3, 4]

    shipment = {
        "id": "001",
        "lane": "West",
        "service": "Air",
        "promise": "2026-02-01",
        "delivered": "2026-02-02",
        "freight": "9.99",
    }
    deliveries = await _post(
        client,
        "deliveries",
        {
            "as_of": "2026-02-02",
            "rows": [shipment, shipment, {**shipment, "id": "1", "delivered": ""}],
        },
    )
    assert deliveries["source"] == "import"
    assert deliveries["overall"]["freight_cents"] == 999
    assert deliveries["overall"]["eligible"] == deliveries["overall"]["pending"] == 1
    assert deliveries["overall"]["coverage_pct"] == 50
    assert (await _post(client, "deliveries", {"rows": []}))["input_rows"] == 0


async def test_buffer_moves_the_four_second_miss_and_exact_equality(client, example):
    report = await _post(client, "dispatch", example)
    edd = next(p for p in report["plans"] if p["id"] == "edd")
    target = next(o for o in edd["orders"] if o["id"] == "WO-4626")
    assert target["trace"][0]["service_seconds"] == 2316
    tz = ZoneInfo(example["timezone"])
    assert datetime.fromtimestamp(target["ready"], tz).isoformat() == "2026-12-16T10:20:04-08:00"
    details = await _post(client, "offers", {**example, "order": "WO-4626"}, selected="edd")
    offers = {o["service"]: o for o in details["offers"]}
    assert target["ready"] + 600 - offers["Ground"]["missed_cutoff"] == 4
    assert offers["Ground"]["late_seconds"] == 5400
    assert offers["Direct"]["freight_cents"] == target["freight_cents"] == 19900
    assert offers["Direct"]["arrival"] == target["arrival"]

    earlier = await _post(client, "dispatch", {**example, "buffer_min": 9})
    assert earlier["plans"][2]["total_cents"] == 92100
    assert earlier["plans"][2]["on_time"] == 14
    assert earlier["plans"][2]["changed"] == 0
    pickup = next(
        q
        for q in example["quotes"]
        if q["lane"] == "Coast" and q["service"] == "Ground" and q["cutoff"] == "2026-12-16T10:30"
    )
    pickup["cutoff"] += ":04"
    details = await _post(client, "offers", {**example, "order": "WO-4626"}, selected="edd")
    exact = next(o for o in details["offers"] if o["service"] == "Ground")
    assert exact["slack"] == 0
    assert exact["late_seconds"] == 0


async def test_manifest_and_schedule_match_selected_timestamps_and_charges(client, example):
    report = await _post(client, "dispatch", example, selected="fifo-1")
    selected = next(p for p in report["plans"] if p["id"] == "fifo-1")
    manifest = await _csv(client, "manifest", example, "fifo-1")
    schedule = await _csv(client, "schedule", example, "fifo-1")
    assert len(manifest) == 14 and len(schedule) == 12  # Two prepacked orders skip production.
    for row in manifest + schedule:
        assert row["input_sha256"] == report["fingerprint"]
        assert row["plan"] == selected["id"]
        assert int(row["capacity_cents_once_per_plan"]) == 31000
    assert sum(int(row["freight_cents"]) for row in manifest) + 31000 == selected["total_cents"]
    for exported, shipment in zip(manifest, selected["orders"], strict=True):
        assert exported["order"] == shipment["id"]
        assert exported["service"] == shipment["service"]
        assert datetime.fromisoformat(exported["arrival"]).timestamp() == shipment["arrival"]
    by_id = {row["order"]: row for row in schedule}
    for shipment in selected["orders"]:
        if shipment["trace"]:
            step = shipment["trace"][0]
            job = by_id[shipment["id"]]
            assert int(job["server"]) == step["server"]
            assert datetime.fromisoformat(job["finish"]).timestamp() == step["finish"]
            assert int(job["worked_seconds"]) == step["earned_seconds"]


async def test_csv_text_and_blank_freight(client, packed):
    packed["orders"][0]["id"] = "   =1+1"
    packed["orders"][0]["lane"] = "@No quotes"
    packed["orders"][0]["service"] = "-Unlisted"
    manifest = await _csv(client, "manifest", packed)
    assert manifest[0]["order"].lstrip("' ") == "=1+1"
    assert manifest[0]["order"].startswith("'")
    assert manifest[0]["lane"].startswith("'")
    assert manifest[0]["requested_service"].startswith("'")
    assert manifest[0]["projected_status"] == "Unserved"
    assert manifest[0]["arrival"] == manifest[0]["freight_cents"] == ""
    assert (await _csv(client, "schedule", packed)) == []


async def test_actuals_join_by_text_id_keep_unknowns_and_cannot_change_forecast(client, packed):
    base = await _post(client, "dispatch", packed)
    assert base["observed"]["rows"] == []
    packed["actuals"] = [
        {"id": "1", "ready": "2026-12-01T08:01", "cost": "0"},
        {
            "id": "001",
            "ready": "2026-12-01T08:03",
            "delivered": "2026-12-01T10:01",
            "cost": "37.42",
        },
    ]
    result = await _post(client, "dispatch", packed)
    assert result["currency"] == "EUR" and result["fingerprint"] != base["fingerprint"]
    assert result["plans"] == base["plans"] and result["best_id"] == base["best_id"]
    actuals = result["observed"]
    first, second = actuals["rows"]
    assert first["id"] == "001" and second["id"] == "1"
    assert first["missed"] and second["missed"] is None
    assert actuals["ready_error"] == {"count": 2, "mae": 90, "bias": 30, "median": 30}
    assert actuals["arrival_error"] == {"count": 1, "mae": 60, "bias": -60, "median": -60}
    assert first["freight_error"] == -100 and second["freight_error"] == 3642
    assert second["actual_cents"] == 0
    packed["quotes"] = []
    observed = (await _post(client, "dispatch", packed))["observed"]
    assert observed["arrival_error"] == {"count": 0, "mae": None, "bias": None, "median": None}
    assert observed["freight_error"]["count"] == 0


async def test_historical_actuals_always_compare_to_requested(client, example):
    example["actuals"] = [
        {
            "id": "WO-4626",
            "ready": "2026-12-16T11:41:12",
            "delivered": "2026-12-16T17:30",
            "cost": "84",
        }
    ]
    result = await _post(client, "dispatch", example, selected="edd")
    assert result["observed"]["ready_error"]["mae"] == 0
    assert result["observed"]["arrival_error"]["mae"] == 0
    assert result["observed"]["freight_error"]["mae"] == 0


def test_dates_resolve_dst_using_explicit_offsets():
    tz = ops.zone("America/Los_Angeles")
    early = ops.clock("2026-11-01T01:30-07:00", tz)
    late = ops.clock("2026-11-01T01:30-08:00", tz)
    assert late - early == 3600
    assert ops.clock("2026-11-01T09:30Z", tz) == late


@pytest.mark.parametrize(
    "clock",
    [
        "2026-03-08T02:30",
        "2026-11-01T01:30",
        "2026-02-29T10:00",
        "2026-12-01T06:00+00:60",
        "2026-12-01T06:00+24:00",
        "2040-01-02",
        "1969-12-31T23:59Z",
    ],
)
def test_bad_dates(clock):
    with pytest.raises(ValueError):
        ops.clock(clock, ops.zone("America/Los_Angeles"))


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("version", 1),
        ("version", True),
        ("currency", "unknown"),
        ("timezone", "No timezone"),
        ("horizon", "2026-12-01T08:00"),
        ("horizon", "2028-01-01T10:00"),
        ("buffer_min", -1),
        ("buffer_min", "0.001"),
        ("buffer_min", 1441),
        ("unexpected", "extra"),
        ("orders", []),
    ],
)
def test_invalid_workspace_options(packed, field, bad):
    packed[field] = bad
    with pytest.raises(ops.BadData):
        ops.normalize(packed)


@pytest.mark.parametrize(
    ("table", "field", "value"),
    [
        ("orders", "quantity", True),
        ("orders", "quantity", "1.5"),
        ("orders", "quantity", 0),
        ("orders", "release", "2026-12-16T22:00"),
        ("orders", "step", 2),
        ("orders", "id", "constructor"),
        ("orders", "id", "name\nline"),
        ("orders", "sku", ""),
        ("orders", "private", "unknown"),
        ("routes", "unit_sec", "0.0001"),
        ("routes", "unit_sec", 0),
        ("routes", "station", "Other"),
        ("routes", "setup_sec", "0.5"),
        ("routes", "step", 2),
        ("stations", "servers", 129),
        ("changes", "servers", 1),
        ("changes", "cost", "$10"),
        ("changes", "cost", "0.001"),
        ("quotes", "transit_min", "0.001"),
        ("quotes", "price", "1e4"),
        ("quotes", "price", "9.999"),
        ("quotes", "cutoff", "2027-01-01T10:00"),
    ],
)
def test_invalid_fields_before_simulation(example, table, field, value, monkeypatch):
    example[table][0][field] = value
    monkeypatch.setattr(api, "dispatch", lambda data: pytest.fail("Invalid input reached dispatch"))
    with pytest.raises(ops.BadData, match=table):
        api.plan_result(example)


@pytest.mark.parametrize("key", ["stations", "changes", "orders", "quotes", "routes", "actuals"])
def test_duplicate_composite_keys(example, key):
    example["actuals"] = [{"id": example["orders"][0]["id"], "cost": "8.50"}]
    example[key].append(deepcopy(example[key][0]))
    with pytest.raises(ops.BadData, match="duplicate"):
        ops.normalize(example)


def test_closures_and_fully_packed_constraints(packed, example):
    example["stops"] = [
        {"station": "Bottling", "start": "2026-12-16T07:00", "end": "2026-12-16T09:00"},
        {"station": "Bottling", "start": "2026-12-16T08:59", "end": "2026-12-16T10:00"},
    ]
    with pytest.raises(ops.BadData, match="overlap"):
        ops.normalize(example)
    example["stops"][1]["start"] = "2026-12-16T09:00"
    assert len(ops.normalize(example)["stops"]) == 2
    packed["orders"][0]["pack_min"] = 5
    with pytest.raises(ops.BadData, match="packed"):
        ops.normalize(packed)


async def test_actuals_and_row_diagnostics(client, packed):
    packed["actuals"] = [{"id": "unknown", "cost": "1"}]
    assert (await client.post("/api/ops/dispatch", json=packed)).status_code == 422
    packed["actuals"] = [
        {"id": "001", "ready": "2026-12-01T08:00", "delivered": "2026-12-01T07:00"}
    ]
    with pytest.raises(ops.BadData, match="precedes"):
        ops.normalize(packed)
    packed["orders"][0]["quantity"] = "private input value"
    packed["quotes"][0]["price"] = "-11"
    response = await client.post("/api/ops/dispatch", json=packed)
    assert response.status_code == 422 and "private input value" not in response.text
    first, second = response.json()["detail"]
    assert "orders row 2" in first and "quantity" in first
    assert "quotes row 2" in second and "price" in second


def test_work_caps(packed, example):
    packed["orders"] = [{**packed["orders"][0], "id": str(i)} for i in range(2000)]
    packed["quotes"] = [{**packed["quotes"][0], "service": str(i)} for i in range(10)]
    assert len(ops.normalize(packed)["orders"]) == 2000
    packed["quotes"].append({**packed["quotes"][0], "service": "more"})
    with pytest.raises(ops.BadData, match="20,000"):
        ops.normalize(packed)
    packed["orders"].append(packed["orders"][0])
    with pytest.raises(ops.BadData, match="2,000"):
        ops.normalize(packed)
    example["routes"] = [{**example["routes"][0], "step": i} for i in range(1, 6)]
    example["orders"] = [{**example["orders"][0], "id": str(i)} for i in range(1600)]
    with pytest.raises(ops.BadData, match="30,000"):
        ops.normalize(example)


@pytest.mark.parametrize(
    "raw",
    [
        b"[]",
        b"not-json",
        b'{"a":NaN}',
        b'{"a":Infinity}',
        b'{"a":-Infinity}',
        b'{"a":1,"a":2}',
        b'{"nested":{"prototype":"value"}}',
        b'{"a":"\\ud800"}',
        b"\xff",
        b"[" * 1500 + b"]" * 1500,
    ],
)
async def test_reject_malformed_payload(client, raw):
    response = await client.post(
        "/api/ops/dispatch", content=raw, headers={"content-type": "application/json"}
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("url", "body"),
    [
        ("offers", {}),
        ("offers", {"order": "missing"}),
        ("dispatch?selected=unknown", {}),
        ("manifest?selected=unknown", {}),
        ("schedule?selected=unknown", {}),
    ],
)
async def test_bad_selections(client, packed, url, body):
    response = await client.post("/api/ops/" + url, json={**packed, **body})
    assert response.status_code == 422


@pytest.mark.parametrize("task", ["deliveries", "production"])
async def test_reject_ambiguous_historical_inputs(client, task):
    for payload in [
        {"as_of": "today", "rows": []},
        {"rows": [{"private": "discard"}]},
        {"rows": [], "orders": []},
    ]:
        assert (await client.post(f"/api/ops/{task}", json=payload)).status_code == 422


async def test_media_and_size_limits(client):
    assert (await client.post("/api/ops/dispatch", content=b"{}")).status_code == 415
    for task, limit in [("dispatch", ops.MAX_INPUT), ("sheet", 4 * 1024 * 1024)]:
        response = await client.post(
            f"/api/ops/{task}",
            content=b" " * (limit + 1),
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 413
    assert (await client.post("/api/ops/dispatch?selected=" + "a" * 49, json={})).status_code == 422


async def test_timeout_releases_slot(client, monkeypatch, packed):
    async def stalled(*args, cancellable):
        assert cancellable
        await anyio.sleep_forever()

    monkeypatch.setattr(api.to_process, "run_sync", stalled)
    monkeypatch.setattr(api, "OPERATIONS_TIMEOUT", 0.1)
    assert (await client.post("/api/ops/dispatch", json=packed)).status_code == 504
    assert slots.borrowed_tokens == 0
    assert (await client.get("/health")).status_code == 200


async def test_busy_shared_budget_then_recovery(client, packed):
    # Occupy both workers in the ASGI event loop without sleeping or racing another request.
    borrowers = [object() for _ in range(slots.total_tokens)]
    for borrower in borrowers:
        await slots.acquire_on_behalf_of(borrower)
    try:
        for endpoint in ("dispatch", "production", "manifest"):
            response = await client.post(f"/api/ops/{endpoint}", json=packed)
            assert response.status_code == 429
            assert response.headers["retry-after"] == "1"
        assert (await client.get("/health")).status_code == 200
    finally:
        for borrower in borrowers:
            slots.release_on_behalf_of(borrower)
    assert slots.borrowed_tokens == 0
    assert (await _post(client, "dispatch", packed))["feasible"]


async def test_large_packed_import_including_utf8_bom_and_exact_price(client, packed):
    packed["orders"] = [{**packed["orders"][0], "id": f"批次-{i:04d}"} for i in range(2000)]
    raw = json.dumps(packed, ensure_ascii=False).encode("utf-8-sig")
    response = await client.post(
        "/api/ops/dispatch?compact=true",
        content=raw,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["best_id"] == "requested"
    first = result["plans"][0]
    assert first["orders"][0]["id"] == "批次-0000"
    assert first["on_time"] == 2000 and first["total_cents"] == 2000 * 3642
    assert first["fixed_units"] == 20000 and first["produced_units"] == 0
    assert all("orders" not in p for p in result["plans"][1:])


@pytest.mark.parametrize("permanent", [False, True])
async def test_worker_disconnect_retries_once_within_original_slot(
    client, monkeypatch, packed, permanent
):
    original = api.to_process.run_sync
    calls = []

    async def disconnect(*args, cancellable):
        calls.append(slots.borrowed_tokens)
        if permanent or len(calls) == 1:
            raise anyio.BrokenWorkerProcess
        return await original(*args, cancellable=cancellable)

    monkeypatch.setattr(api.to_process, "run_sync", disconnect)
    response = await client.post("/api/ops/dispatch", json=packed)
    assert response.status_code == (503 if permanent else 200)
    assert calls == [1, 1]
    assert slots.borrowed_tokens == 0
    if permanent:
        assert response.headers["retry-after"] == "1"
    else:
        assert response.json()["feasible"]
