"""Integer store service audit. All inputs in units, targets in whole percent."""

from collections import deque
from itertools import accumulate, pairwise


def bounds(demand, lost, target=98):
    """Sharp count bounds if only the total number of missing units is known."""
    if not (1 <= target <= 100 and 0 <= lost <= sum(demand) and all(x > 0 for x in demand)):
        raise ValueError("Check count and target ranges. Exclude inactive outlets.")

    def pack(budget, weights):
        return sum(x <= budget for x in accumulate(sorted(weights)))

    safe = [d * (100 - target) // 100 for d in demand]
    passing = pack(sum(demand) - lost, [d - a for d, a in zip(demand, safe)])
    failing = pack(lost, [a + 1 for a in safe])
    return len(demand) - passing, failing


def audit(demand, losses, target=98):
    """Service summary with a paired store denominator."""
    if len(demand) != len(losses) or any(x < 0 or x > d for x, d in zip(losses, demand)):
        raise ValueError("Invalid loss vector")
    live = [(d, x) for d, x in zip(demand, losses) if d]
    if not live:
        raise ValueError("No requested units")
    d = [v for v, _ in live]
    total, lost = sum(d), sum(losses)
    lo, hi = bounds(d, lost, target)
    gaps = [max(0, x - v * (100 - target) // 100) for v, x in live]
    floor = max(0, lost - sum(v * (100 - target) // 100 for v in d))
    rates = sorted(100 * (v - x) / v for v, x in live)
    k = (len(d) + 9) // 10
    return {
        "n": len(d),
        "units": total,
        "lost": lost,
        "fill": 100 * (total - lost) / total,
        "lower": lo,
        "upper": hi,
        "failed": sum(x > 0 for x in gaps),
        "touched": sum(x > 0 for x in losses),
        "worst": rates[0],
        "bottom_mean": sum(rates[:k]) / k,
        "reserve": sum(gaps),
        "pooled_min": floor,
    }


def flow_min(rows, shortages, safe, *, peak=None, witness=None):
    """Clairvoyant minimum total reserve with fixed shortages by dispatch.

    Push tolerable losses through source -> days -> stores -> sink.
    Residual cut capacity certifies maximum flow. No per-day limit on rescue.
    """
    m, n = len(rows), len(safe)
    source, sink = m + n, m + n + 1
    edges = []
    if m != len(shortages) or any(x < 0 for x in safe):
        raise ValueError("Invalid daily constraints")
    for t, (ds, loss) in enumerate(zip(rows, shortages)):
        if len(ds) != n or not 0 <= loss <= sum(ds) or min(ds) < 0:
            raise ValueError("Invalid daily demand or loss")
        edges.append((source, t, loss))
        for i, d in enumerate(ds):
            edges.append((t, m + i, d))
    for i, a in enumerate(safe):
        edges.append((m + i, sink, a))
    return sum(shortages) - _max_flow(source, sink, edges, peak, witness)


def prefix_min(rows, shortages, target=98, *, peak=None, witness=None):
    """Minimum aggregate reserve when every prefix of each store must pass.

    An unserved unit enters its store chain on its original request date.
    All previous losses must pass through the same onward edge as today's.
    """
    if not rows or not 1 <= target <= 100:
        raise ValueError("Check rows and target")
    m, n = len(rows), len(rows[0])
    source, sink = m + m * n, m + m * n + 1
    edges = []
    total = [0] * n
    for t, (ds, loss) in enumerate(zip(rows, shortages, strict=True)):
        if len(ds) != n or not 0 <= loss <= sum(ds) or min(ds) < 0:
            raise ValueError("Invalid daily demand or loss")
        edges.append((source, t, loss))
        for i, d in enumerate(ds):
            total[i] += d
            node = m + t * n + i
            edges.append((t, node, d))
            nxt = node + n if t < m - 1 else sink
            edges.append((node, nxt, total[i] * (100 - target) // 100))
    return sum(shortages) - _max_flow(source, sink, edges, peak, witness)


def _max_flow(source, sink, edges, peak, witness):
    """Edmonds-Karp on a directed graph without parallel edges."""
    cap = [{} for _ in range(sink + 1)]
    for u, v, capacity in edges:
        if capacity:
            cap[u][v] = capacity
            cap[v][u] = 0

    residual = [r.copy() for r in cap]
    if peak is not None:
        # First saturate mandatory losses at each date, then restore full supply.
        for day in cap[source]:
            residual[source][day] = max(0, cap[source][day] - peak)
    flow = 0
    while True:
        prev = {source: None}
        queue = deque([source])
        while queue and sink not in prev:
            u = queue.popleft()
            for v, c in residual[u].items():
                if c and v not in prev:
                    prev[v] = u
                    queue.append(v)
        if sink not in prev:
            if peak is None:
                break
            if any(residual[source].values()):
                raise ValueError("Daily standby capacity is insufficient")
            for day, amount in cap[source].items():
                residual[source][day] += min(peak, amount)
            peak = None
            continue
        v, take = sink, sum(cap[source].values())
        while v != source:
            u = prev[v]
            take = min(take, residual[u][v])
            v = u
        v = sink
        while v != source:
            u = prev[v]
            residual[u][v] -= take
            residual[v][u] += take
            v = u
        flow += take
    assert flow == sum(c for u in prev for v, c in cap[u].items() if v not in prev)
    if witness is not None:
        witness.update(
            {(u, v): c - residual[u][v] for u, adj in enumerate(cap) for v, c in adj.items() if c}
        )
    return flow


def schedule(rows, target=98, shock=False):
    """Fixed daily cumulative allowance or the same losses packed at the end."""
    amounts = [sum(ds) for ds in rows]
    quota = [0] + [v * (100 - target) // 100 for v in accumulate(amounts)]
    if not shock:
        return [b - a for a, b in pairwise(quota)]
    remaining = quota[-1]
    result = []
    for amount in reversed(amounts):
        result.append(min(remaining, amount))
        remaining -= result[-1]
    return result[::-1]


def allocate(rows, shortages, rule, target=98, reverse=False):
    """Online allocation with current requests visible. No future denominators."""
    if not rows or not 1 <= target <= 100:
        raise ValueError("Check rows and target")
    n = len(rows[0])
    cumulative, lost = [0] * n, [0] * n
    records = []
    for ds, short in zip(rows, shortages, strict=True):
        if not 0 <= short <= sum(ds) or min(ds) < 0 or len(ds) != n:
            raise ValueError("Invalid daily demand or loss")
        cumulative = [a + b for a, b in zip(cumulative, ds)]
        total = sum(ds)
        today = [0] * n
        sign = -1 if reverse else 1
        if rule == "daily" and total:
            # Apportion the units served, then take the complement as losses.
            served = total - short
            floors, remainders = zip(*(divmod(d * served, total) for d in ds))
            order = sorted(range(n), key=lambda i: (-remainders[i], sign * i))
            today = [d - f for d, f in zip(ds, floors)]
            for i in order[: served - sum(floors)]:
                today[i] -= 1
        elif rule in {"carry", "guard"}:
            # Assign the next loss to the outlet furthest below its running quota.
            for _ in range(short):
                i = max(
                    (j for j in range(n) if today[j] < ds[j]),
                    key=lambda j: (
                        cumulative[j] * (100 - target) - 100 * (lost[j] + today[j]),
                        sign * j,
                    ),
                )
                if rule == "guard" and (lost[i] + today[i] + 1) * 100 > cumulative[i] * (
                    100 - target
                ):
                    # Restore the balance at this cutoff, before requests expire.
                    break
                today[i] += 1
        elif rule != "daily":
            raise ValueError("Unknown rule")
        assert sum(today) <= short if rule == "guard" else sum(today) == short
        assert all(0 <= x <= d for x, d in zip(today, ds))
        lost = [a + b for a, b in zip(lost, today)]
        records.append(today)
    return records
