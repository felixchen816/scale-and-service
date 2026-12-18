"""Public request boundaries. Validation failures must precede simulation."""

import asyncio
import json

import anyio
import pytest
from anyio import to_process
from httpx import ASGITransport, AsyncClient

from factory_twin import web
from factory_twin.inputs import MAX_BYTES, example

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=web.app), base_url="http://test") as session:
        yield session


@pytest.fixture
def reject_compute(monkeypatch):
    async def unexpected(*args, **kwargs):
        pytest.fail("A rejected input reached a simulation worker")

    monkeypatch.setattr(to_process, "run_sync", unexpected)


@pytest.fixture
def scenario():
    return example("teaching").model_dump()


async def post_raw(client, data):
    return await client.post(
        "/api/compare",
        content=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"{",
        b"null",
        b"[]",
        b"\xff\xfe",
        b'{"orders":[],"orders":[]}',
        b'{"a":{"__proto__":{}}}',
        b'{"Constructor":"x"}',
        b'{"prototype":[]}',
        b"[" * 1500 + b"]" * 1500,
    ],
)
async def test_bad_documents(client, reject_compute, data):
    response = await post_raw(client, data)
    assert response.status_code == 422
    assert response.json()["detail"]


@pytest.mark.parametrize(
    "number",
    ["NaN", "Infinity", "-Infinity", "1e1000", "1e-4", "1.0001", "1.000000000000000000001"],
)
async def test_numeric_tokens_checked_before_float_conversion(
    client, reject_compute, scenario, number
):
    scenario["orders"][0]["pack"] = "<numeric>"
    raw = json.dumps(scenario).replace('"<numeric>"', number)
    assert (await post_raw(client, raw)).status_code == 422


@pytest.mark.parametrize(
    ("path", "value", "detail"),
    [
        ("version", 2, "version"),
        ("arrival_rate", 0, "arrival_rate"),
        ("arrival_schedule", [], "arrival_schedule"),
        ("minutes", 1441, "minutes"),
        ("machines.0.name", "minute", "machines.0.name"),
        ("machines.0.name", "PRESS", "machines"),
        ("machines.0.process_time", 0, "machines.0.process_time"),
        ("machines.0.parallel_units", 13, "machines.0.parallel_units"),
        ("machines.0.downtime_minutes", [5, 5], "downtime_minutes"),
        ("machines.0.downtime_minutes", [30], "machines.0"),
        (
            "machines.0.process_time_schedule",
            [
                {"start": 2, "end": 6, "value": 2},
                {"start": 5, "end": 7, "value": 3},
            ],
            "process_time_schedule",
        ),
        ("orders.0.quantity", True, "orders.0.quantity"),
        ("orders.0.quantity", "2", "orders.0.quantity"),
        ("orders.0.quantity", 0, "orders.0.quantity"),
        ("orders.0.release", 30, "orders.0.release"),
        ("orders.0.services", ["Standard", "Standard"], "orders.0.services"),
        ("orders.0.services", ["Unknown"], "orders.0.services"),
        ("orders.0.id", "=1+2", "orders.0.id"),
        ("orders.0.id", "<br>", "orders.0.id"),
        ("services.0.pickups", [10, 10], "pickups"),
        ("services.0.pickups", [10, 5], "pickups"),
        ("services.0.pickups", list(range(33)), "pickups"),
        ("services.0.cents", 0.1, "services.0.cents"),
        ("services.0.transit", -1, "services.0.transit"),
        ("services.1.id", "Standard", "services"),
        ("changes.0.station", "Unknown", "changes.0.station"),
        ("changes.0.value", 1.1, "changes.0.value"),
        ("changes.0.cents", -1, "changes.0.cents"),
    ],
)
async def test_invalid_fields(client, reject_compute, scenario, path, value, detail):
    *prefix, last = path.split(".")
    node = scenario
    for part in prefix:
        node = node[int(part)] if isinstance(node, list) else node[part]
    node[last] = value
    response = await client.post("/api/compare", json=scenario)
    assert response.status_code == 422
    assert detail in response.json()["detail"]


@pytest.mark.parametrize("key", ["orders", "changes"])
async def test_duplicate_ids_and_alternatives(client, reject_compute, scenario, key):
    scenario[key].append(scenario[key][0])
    response = await client.post("/api/compare", json=scenario)
    assert response.status_code == 422
    assert key in response.json()["detail"]


@pytest.mark.parametrize(
    ("units", "orders", "changes", "detail"),
    [
        (101, 2, 1, "200 units"),  # 202 units
        (175, 1, 4, "2400"),  # 175 units x 3 stations x 5 variants
        (1, 6, 1, "96"),  # 2 variants x 2**6 service combinations
    ],
)
async def test_reject_excess_work_before_simulation(
    client, reject_compute, scenario, units, orders, changes, detail
):
    scenario["orders"] = [
        {**scenario["orders"][0], "id": f"Order-{i}", "quantity": units} for i in range(orders)
    ]
    scenario["changes"] = [{**scenario["changes"][0], "value": i + 2} for i in range(changes)]
    response = await client.post("/api/compare", json=scenario)
    assert response.status_code == 422
    assert detail in response.json()["detail"]


async def test_encoding_and_size(client, reject_compute, scenario):
    raw = json.dumps(scenario).encode()

    async def chunks():
        yield raw.ljust(MAX_BYTES)
        yield b" "

    assert (await client.post("/api/compare", content=raw)).status_code == 415
    assert (await post_raw(client, chunks())).status_code == 413


async def test_validation_never_echoes_submitted_values(client, reject_compute, scenario):
    scenario["orders"][0]["quantity"] = "private-input-example"
    response = await client.post("/api/compare", json=scenario)
    assert response.status_code == 422
    assert "private-input-example" not in response.text
    assert response.headers["cache-control"] == "no-store"


async def test_max_bytes_and_exact_precision_accepted(client, scenario):
    scenario["orders"][0]["release"] = 0.001
    raw = json.dumps(scenario).encode().ljust(MAX_BYTES)
    response = await post_raw(client, raw)
    assert response.status_code == 200
    assert response.json()["scenario"]["orders"][0]["release"] == 0.001


async def test_isolation_across_concurrent_requests_and_replay(client, scenario):
    other = example("teaching").model_dump()
    other["orders"][0]["id"] = "Other-order"
    other["services"][0]["pickups"][0] -= 1
    first, second = await asyncio.gather(
        client.post("/api/compare", json=scenario),
        client.post("/api/compare", json=other),
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["scenario"] == scenario
    assert second.json()["scenario"] == other
    assert first.json()["fingerprint"] != second.json()["fingerprint"]
    assert (await client.post("/api/compare", json=scenario)).json() == first.json()


async def test_timeout_cancels_worker_and_frees_capacity(client, monkeypatch, scenario):
    stopped = anyio.Event()

    async def delayed(*args, cancellable, **kwargs):
        assert cancellable
        try:
            await anyio.sleep_forever()
        finally:
            stopped.set()

    monkeypatch.setattr(to_process, "run_sync", delayed)
    monkeypatch.setattr(web, "TIMEOUT", 0.1)
    response = await client.post("/api/compare", json=scenario)
    assert response.status_code == 504
    assert stopped.is_set()
    assert web.slots.borrowed_tokens == 0


async def test_busy_and_recovery(client, monkeypatch, scenario):
    both_started, finish = anyio.Event(), anyio.Event()
    active = []

    async def delayed(function, *args, **kwargs):
        active.append(args)
        if len(active) == 2:
            both_started.set()
        await finish.wait()
        return function(*args)

    monkeypatch.setattr(to_process, "run_sync", delayed)
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(client.post("/api/compare", json=scenario)) for _ in range(2)]
        with anyio.fail_after(2):
            await both_started.wait()
            busy = await client.post("/api/compare", json=scenario)
            assert busy.status_code == 429
            assert busy.headers["retry-after"] == "1"
            assert (await client.get("/health")).status_code == 200
            finish.set()
    assert all(t.result().status_code == 200 for t in tasks)
    assert web.slots.borrowed_tokens == 0
    assert (await client.post("/api/compare", json=scenario)).status_code == 200
