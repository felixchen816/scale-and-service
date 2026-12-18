"""Measure isolated local planning workloads without a browser or external services."""

import argparse
import gc
import json
import math
import platform
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
CASES = ("teaching", "shift", "stress", "fremont")


def stress():
    """Exercise all four public caps together, including the JSON byte cap."""
    from factory_twin.inputs import MAX_BYTES

    payload = {
        "name": "Benchmark",
        "version": 1,
        "minutes": 1440,
        "machines": [
            {
                "name": f"Station {i}",
                "process_time": (3171 + 1000 * i) / 1000,
                "parallel_units": 2,
                "downtime_minutes": list(range(i, 1440, 12)),
                "process_time_schedule": [
                    {"start": t, "end": t + 60, "value": round(5.123 + t / 1000, 3)}
                    for t in range(0, 1440, 120)
                ],
            }
            for i in range(4)
        ],
        "orders": [
            {
                "id": f"Batch {i}",
                "release": 0.125,
                "quantity": 25,
                "promise": 1200,
                "pack": 2,
                "services": [f"S{i % 5}", f"S{(i + 1) % 5}"] if i < 5 else ["S0"],
            }
            for i in range(8)
        ],
        "services": [
            {
                "id": f"S{i}",
                "transit": 60 - 10 * i,
                "cents": 4000 + 500 * i,
                "pickups": list(range(45, 1441, 45)),
            }
            for i in range(5)
        ],
        "changes": [
            {"station": "Station 3", "kind": "parallel", "value": 3, "cents": 9000},
            {"station": "Station 3", "kind": "faster", "value": 3.99, "cents": 6000},
        ],
    }
    return json.dumps(payload).encode().ljust(MAX_BYTES, b" ")


def workload(case):
    if case == "fremont":
        from factory_twin.config import load_multi_stage_scenarios
        from factory_twin.multi_stage import simulate_production_line

        (scenario,) = load_multi_stage_scenarios(
            ROOT / "examples/tesla_fremont_model3y_scenario.json"
        )

        def factory():
            s = scenario
            result = simulate_production_line(s.line, s.minutes, s.arrival_rate, s.arrival_schedule)
            return f"{result['completed']} done, {result['total_wip']} WIP"

        return factory

    from factory_twin.inputs import example, parse_scenario
    from factory_twin.planning import compare

    raw = stress() if case == "stress" else example(case).model_dump_json().encode()

    def plan():
        result = compare(parse_scenario(raw))
        encoded = result.model_dump_json().encode()
        return (
            f"{len(result.plans)} plans, {len(result.runs)} lines, "
            f"{result.runs[0].completed} done, {len(encoded)} B JSON"
        )

    return plan


def measure(case, repeats):
    run = workload(case)
    expected = run()
    elapsed = []
    for _ in range(repeats):
        gc.collect()
        start = time.perf_counter_ns()
        result = run()
        elapsed.append((time.perf_counter_ns() - start) / 1e6)
        if result != expected:
            raise RuntimeError(f"inconsistent output for {case}")
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mib = rss / (1024**2 if sys.platform == "darwin" else 1024)
    p95 = sorted(elapsed)[math.ceil(repeats * 0.95) - 1]
    print(
        f"{case:10}  {statistics.median(elapsed):8.2f}  {p95:8.2f}  "
        f"{max(elapsed):8.2f}  {mib:8.2f}  {expected}",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    if args.repeats <= 0:
        parser.error("repeats must be positive")
    if args.case:
        measure(args.case, args.repeats)
    else:
        print(platform.platform(), platform.python_version(), args.repeats, "repeats", flush=True)
        print("case        median ms    p95 ms    max ms   RSS MiB  result", flush=True)
        for name in CASES:
            subprocess.run(
                [sys.executable, __file__, "--case", name, "--repeats", str(args.repeats)],
                check=True,
            )
