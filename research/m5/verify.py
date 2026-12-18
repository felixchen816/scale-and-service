"""Audit base M5 comparisons from the local panel, independently of the study code.

Use Python 3.12 and pass the CSV produced by extract.py. No files are written.
"""

import argparse
import csv
from collections import Counter, defaultdict, deque
from datetime import date, timedelta
from fractions import Fraction
from heapq import heapify, heappop, heappush
from itertools import accumulate, pairwise, product
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results" / "m5.csv"
STORES = tuple(f"{s}_{n}" for s, m in (("CA", 4), ("TX", 3), ("WI", 3)) for n in range(1, m + 1))
DEPTS = ("FOODS_1", "FOODS_2", "FOODS_3", "HOBBIES_1", "HOBBIES_2", "HOUSEHOLD_1", "HOUSEHOLD_2")
SCOPES = [("department", d) for d in DEPTS] + [("pooled", "ALL"), ("matched", "ALL")]


def read_panel(path):
    dates = [(date(2011, 1, 29) + timedelta(days=k)).isoformat() for k in range(1941)]
    values = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == ["date", "store", "dept", "units"]
        for day, store, dept, units in reader:
            key = day, store, dept
            assert key not in values and units.isdecimal(), (key, units)
            values[key] = int(units)
    assert len(values) == 1941 * 10 * 7
    assert all(k in values for k in product(dates, STORES, DEPTS)), "Unexpected panel keys"
    return dates, values


def quotas(rows):
    # The number of completed groups of 50 telescopes over a fresh block.
    totals = accumulate(map(sum, rows), initial=0)
    return [b // 50 - a // 50 for a, b in pairwise(totals)]


def replay(rows, limits):
    """Allocate missed units directly and keep the three policies independent."""
    n = len(STORES)
    volume = [0] * n
    daily, carry, guard = [0] * n, [0] * n, [0] * n
    rescue = []
    for day, limit in zip(rows, limits, strict=True):
        units = sum(day)
        assert 0 <= limit <= units
        if not units:
            rescue.append(0)
            continue
        volume = [v + d for v, d in zip(volume, day)]
        # Largest remainder of losses (high IDs first) complements the rule for deliveries.
        shares = [Fraction(d * limit, units) for d in day]
        today = [int(x) for x in shares]
        order = sorted(range(n), key=lambda i: (shares[i] % 1, i), reverse=True)
        for i in order[: limit - sum(today)]:
            today[i] += 1
        assert sum(today) == limit and all(0 <= x <= d for x, d in zip(today, day))
        daily = [x + y for x, y in zip(daily, today)]

        # Each store offers up to d tickets with successive scores 50 points apart.
        # Materialize only the next ticket of each store, highest score and ID first.
        for losses in (carry, guard):
            heap = [(50 * losses[i] - volume[i], -i) for i in range(n) if day[i]]
            heapify(heap)
            available = list(day)
            left = limit
            while left and (losses is carry or heap[0][0] <= -50):
                score, code = heappop(heap)
                i = -code
                losses[i] += 1
                left -= 1
                available[i] -= 1
                if available[i]:
                    heappush(heap, (score + 50, code))
            if losses is guard:
                assert all(50 * x <= v for x, v in zip(guard, volume))
                rescue.append(left)

    assert sum(carry) == sum(daily) == sum(guard) + sum(rescue) == sum(limits)
    result = {"n": sum(d > 0 for d in volume), "units": sum(volume), "planned": sum(limits)}
    for name, losses in (("daily", daily), ("carry", carry)):
        live = [(d, x) for d, x in zip(volume, losses) if d]
        result[name + "_failed"] = sum(100 * (d - x) < 98 * d for d, x in live)
        result[name + "_repair"] = sum(max(0, (98 * d + 99) // 100 - d + x) for d, x in live)
        result[name + "_worst"] = min(Fraction(100 * (d - x), d) for d, x in live)
    return result | {"guard_total": sum(rescue), "guard_peak": max(rescue)}


def max_use(rows, limits, cumulative):
    """Dinic flow of allowance credits, a dual orientation to the study network.

    A store earns a credit on crossing each multiple of 50. It can bank that
    credit for a later day or spend it at a day with a request. End-only
    service instead grants all credits at the start. Only day nodes can spend
    credits at the sink, up to the number of losses required on that date.
    """
    t = len(rows)
    source, sink = 0, 1
    graph = [[] for _ in range(2 + t * (1 + len(STORES)))]

    def edge(u, v, capacity):
        if capacity:
            graph[u].append([v, capacity, len(graph[v])])
            graph[v].append([u, 0, len(graph[u]) - 1])

    for day, limit in enumerate(limits):
        edge(day + 2, sink, limit)
    for i, sales in enumerate(zip(*rows)):
        start = 2 + t * (1 + i)
        total = sum(sales) // 50
        if not cumulative:
            edge(source, start, total)
        previous = 0
        for day, current in enumerate(accumulate(sales)):
            node = start + day
            if cumulative:
                edge(source, node, current // 50 - previous // 50)
            previous = current
            if day + 1 < t:
                edge(node, node + 1, total)
            edge(node, 2 + day, sales[day])

    def send(u, maximum):
        if u == sink:
            return maximum
        while cursor[u] < len(graph[u]):
            arc = graph[u][cursor[u]]
            v, capacity, back = arc
            if capacity and level[v] == level[u] + 1:
                push = send(v, min(capacity, maximum))
                if push:
                    arc[1] -= push
                    graph[v][back][1] += push
                    return push
            cursor[u] += 1
        return 0

    flow = 0
    while True:
        level = [-1] * len(graph)
        level[source] = 0
        queue = deque([source])
        while queue:
            u = queue.popleft()
            for v, capacity, _ in graph[u]:
                if capacity and level[v] == -1:
                    level[v] = level[u] + 1
                    queue.append(v)
        if level[sink] == -1:
            return flow
        cursor = [0] * len(graph)
        while pushed := send(source, sum(limits)):
            flow += pushed


def verify_contracts(rows, limits, output, key):
    # Ignoring each store's date-specific eligibility yields necessary aggregate bounds.
    allowances = [
        sum(x // 50 for x in totals) for totals in zip(*(accumulate(r) for r in zip(*rows)))
    ]
    for contract in ("end", "prefix"):
        cumulative = contract == "prefix"
        total, peak = (int(output[contract + "_" + suffix]) for suffix in ("total", "peak"))
        assert 0 <= peak <= max(limits) and peak <= total <= sum(limits), key
        used = max_use(rows, limits, cumulative)
        assert total == sum(limits) - used, (key, contract, "total")
        for cap in (peak, peak - 1):
            if cap < 0:
                continue
            mandatory = [max(0, x - cap) for x in limits]
            feasible = max_use(rows, mandatory, cumulative) == sum(mandatory)
            assert feasible == (cap == peak), (key, contract, "peak", cap)
        for k in range(1 if cumulative else len(rows), len(rows) + 1):
            assert sum(limits[:k]) - allowances[k - 1] <= total, key
            assert sum(max(0, x - peak) for x in limits[:k]) <= allowances[k - 1], key
    for suffix in ("total", "peak"):
        assert (
            int(output["end_" + suffix])
            <= int(output["prefix_" + suffix])
            <= int(output["guard_" + suffix])
        ), key


def report(label, pairs):
    # Differences are carry minus daily, for each separately billed department-block.
    signs = lambda v: (v > 0) - (v < 0)
    counts = Counter((signs(h), signs(r)) for h, r in pairs)
    h, r = map(sum, zip(*pairs))
    print(f"{label} ({len(pairs)} pairs) · higher H and lower R {counts[1, -1]}")
    print("  Counts by H (rows) and R (columns), lower / equal / higher")
    for a in range(-1, 2):
        print(" ", [counts[a, b] for b in range(-1, 2)])
    print(f"  Fee difference {h}h {r:+}g")
    if h * r < 0:
        print(f"  Positive break-even h/g = {Fraction(-r, h)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    args = parser.parse_args()
    dates, values = read_panel(args.panel)
    outputs = {}
    with RESULTS.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream):
            if record["scenario"] == "base":
                key = int(record["block"]), record["scope"], record["dept"]
                assert key not in outputs, key
                outputs[key] = record
    assert len(outputs) == 69 * len(SCOPES), len(outputs)
    groups = defaultdict(list)
    for block in range(1, 70):
        start = 9 + (block - 1) * 28
        window = dates[start : start + 28]
        data = {d: [[values[t, s, d] for s in STORES] for t in window] for d in DEPTS}
        data["ALL"] = [[sum(col) for col in zip(*days)] for days in zip(*data.values())]
        matched = list(map(sum, zip(*(quotas(data[d]) for d in DEPTS))))
        for scope, dept in SCOPES:
            key = block, scope, dept
            out = outputs.pop(key)
            assert (out["start"], out["end"]) == (window[0], window[-1]), key
            rows = data[dept]
            limits = matched if scope == "matched" else quotas(rows)
            actual = replay(rows, limits)
            for column, value in actual.items():
                tolerance = Fraction(1, 200_000) if column.endswith("_worst") else 0
                assert abs(Fraction(out[column]) - value) <= tolerance, (
                    key,
                    column,
                    value,
                    out[column],
                )
            verify_contracts(rows, limits, out, key)
            groups[scope, block == 69].append(
                (
                    actual["carry_failed"] - actual["daily_failed"],
                    actual["carry_repair"] - actual["daily_repair"],
                )
            )
    assert not outputs
    for (scope, extra), pairs in groups.items():
        report(scope + (" extra block" if extra else " main blocks"), pairs)
    print("Verified 621 base comparisons and both reserve contracts for every row.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the checks are enabled.")
    main()
