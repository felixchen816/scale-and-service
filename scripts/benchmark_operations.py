"""Measure bundled audits and dispatch requests through the real ASGI and worker path."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
CASES = ("page", "example", "production", "deliveries", "1k", "2k", "2k-full", "2k-pair")


def synthetic(count):
    """12 hours of work, including dated stops and 10,000 priced departures."""
    start = datetime(2026, 12, 1, 6, tzinfo=UTC)

    def stamp(seconds):
        return (start + timedelta(seconds=seconds)).isoformat()

    return {
        "version": 2,
        "currency": "USD",
        "timezone": "UTC",
        "buffer_min": 2,
        "as_of": stamp(0),
        "horizon": stamp(43200),
        "orders": [
            {
                "id": f"Order-{i}",
                "sku": f"S{i % 16}",
                "quantity": 1 + i % 17,
                "lane": "West",
                "release": stamp(10 * i),
                "promise": stamp(18000 + 10 * i),
                "pack_min": 4,
                "service": "T9",
            }
            for i in range(count)
        ],
        "stations": [{"station": f"W{i}", "servers": 1} for i in range(32)],
        "stops": [
            {"station": f"W{i}", "start": stamp(t), "end": stamp(t + 60)}
            for i in range(32)
            for t in range(0, 78 * 540, 540)
        ],
        "routes": [
            {
                "sku": f"S{sku}",
                "station": f"W{(sku + 16 * (step - 1)) % 32}",
                "step": step,
                "setup_sec": 20,
                "unit_sec": "3.275",
            }
            for sku in range(16)
            for step in range(1, 4 if sku < 8 else 3)
        ],
        "quotes": [
            {
                "lane": "West",
                "service": f"T{s}",
                "cutoff": stamp(45 * i),
                "departure": stamp(45 * i + 60),
                "transit_min": 150 - 10 * s,
                "price": 15 + s,
            }
            for s in range(10)
            for i in range(1000)
        ],
        "changes": [{"station": "W0", "servers": n, "cost": n * 20} for n in (2, 3)],
    }


def request(case):
    from factory_twin.operations_web import example_plan

    if case == "page":
        return "GET", "/", None
    if case in ("production", "deliveries"):
        return "POST", "/api/ops/" + case, b"{}"
    payload = example_plan() if case == "example" else synthetic(1000 if case == "1k" else 2000)
    query = "" if case == "2k-full" else "?compact=true"
    return "POST", "/api/ops/dispatch" + query, json.dumps(payload, separators=(",", ":")).encode()


def check(case, content):
    """Verify the requested work ran successfully before timing further repetitions."""
    if case == "page":
        if b"WO-4626" not in content:
            raise RuntimeError("expected the populated desktop board")
        return
    result = json.loads(content)
    if case == "production":
        correct = result["overall"]["accepted"] == 59
    elif case == "deliveries":
        correct = result["overall"]["eligible"] == 7020
    elif case == "example":
        correct = result["best_id"] == "edd" and len(result["plans"][0]["orders"]) == 14
    else:
        count = 1000 if case == "1k" else 2000
        correct = (
            len(result["plans"]) == 7
            and all(plan["on_time"] == count for plan in result["plans"])
            and sum("orders" in plan for plan in result["plans"]) == (7 if case == "2k-full" else 2)
        )
    if not correct:
        raise RuntimeError(f"unexpected outcome for {case}")


def peak():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024**2 if sys.platform == "darwin" else 1024)


def worker_peak():
    # Keep one worker occupied briefly so the concurrent probe reaches the second.
    time.sleep(0.02)
    return os.getpid(), peak()


async def measure(case, repeats):
    from anyio import to_process
    from httpx import ASGITransport, AsyncClient

    from factory_twin.web import app

    method, url, body = request(case)
    headers = {"Content-Type": "application/json"} if body else {}
    width = 2 if case == "2k-pair" else 1
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://local") as client:

        async def batch():
            then = time.perf_counter_ns()
            responses = await asyncio.gather(
                *(client.request(method, url, content=body, headers=headers) for _ in range(width))
            )
            elapsed = (time.perf_counter_ns() - then) / 1e6
            for response in responses:
                response.raise_for_status()
            return elapsed, [r.content for r in responses]

        first, bodies = await batch()
        check(case, bodies[0])
        size = len(bodies[0])
        digest = hashlib.sha256(bodies[0]).digest()
        del bodies
        samples = []
        for _ in range(repeats):
            elapsed, bodies = await batch()
            if any(hashlib.sha256(b).digest() != digest for b in bodies):
                raise RuntimeError(f"response changed between calls for {case}")
            samples.append(elapsed)
            del bodies

        workers = []
        if case != "page":
            workers = await asyncio.gather(
                *(to_process.run_sync(worker_peak) for _ in range(width))
            )
            if len(dict(workers)) != width:
                raise RuntimeError("could not isolate worker memory readings")
        p95 = sorted(samples)[math.ceil(repeats * 0.95) - 1]
        rss = "+".join(f"{r:.1f}" for _, r in workers) or "-"
        print(
            f"{case:11} {first:8.2f} {statistics.median(samples):8.2f} {p95:8.2f} "
            f"{max(samples):8.2f} {len(body or b''):9} {size:10} {peak():7.1f} {rss}",
            flush=True,
        )


def memory_check(case, repeats):
    """Diagnose Python allocations separately from resident high-water marks."""
    import gc
    import tracemalloc

    if case == "json":
        strings = ["x" * 2000] * 5000

        def run():
            return json.dumps(strings, ensure_ascii=False).encode()
    else:
        from factory_twin.operations_web import _job

        _, _, data = request("2k-full")

        def run():
            return _job("dispatch", data, "", False, "")

    tracemalloc.start()
    print("repeat  response B   RSS MiB  traced live KiB  traced peak MiB", flush=True)
    for i in range(repeats):
        response = run()
        if not isinstance(response, bytes):
            raise TypeError("expected serialized bytes")
        size = len(response)
        del response
        gc.collect()
        live, high = tracemalloc.get_traced_memory()
        print(
            f"{i + 1:6}  {size:10}  {peak():8.1f}  {live / 1024:15.1f}  {high / 1024**2:15.1f}",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--case", choices=CASES)
    group.add_argument("--memory-check", choices=("json", "dispatch"))
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    if args.repeats <= 0:
        parser.error("repeats must be positive")
    if args.memory_check:
        memory_check(args.memory_check, args.repeats)
    elif args.case:
        asyncio.run(measure(args.case, args.repeats))
    else:
        print(platform.platform(), platform.python_version(), args.repeats, "repeats", flush=True)
        print(
            "case        first ms   median      p95      max      in B      out B ASGI MiB worker MiB",
            flush=True,
        )
        for name in CASES:
            subprocess.run(
                [sys.executable, __file__, "--case", name, "--repeats", str(args.repeats)],
                check=True,
            )
