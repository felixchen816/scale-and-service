"""Audit the accounting effect of pooling end-of-period service guarantees.

From the repository root, run
    python3 research/scale_economics.py /path/to/verified/panel.csv
See research/m5/README.md for the M5 input. Python 3.12, standard library only.
This is a follow-up to the original replay. We use 68 periods x 7 departments
and keep the same ten stores, orders, physical resource pool and shortage
calendar for every grouping within each comparison. There are no limits on
reserve by date. This is a retrospective benchmark with known future orders.

For any collection U of accounts, define its deficit as
    sum_t max(0, L_t - d_{outside U,t}) - sum_{G in U} floor(d_G/50).
Optimizing each date's position in a source-days-accounts-sink cut shows that
the largest deficit over all U equals the minimum dated reserve. A partition
of accounts admits only cuts that are unions of its groups. Grouping weakly
increases the subtracted allowance of any such union. We check that every
nonempty proper subset has nonpositive deficit at the finest level BEFORE
using the total allowance formula for coarsenings. This also covers all slot
subdivisions k, as floor(k*d/50)/k >= floor(d/50). Only the empty and full
set can then determine the answer. With these proper cuts slack,
divisibility requires zero reserve since overall losses never exceed 2 percent.

scale_econ.csv averages total reserve uniformly over all unlabeled equal-size
partitions. A partition is fixed across all 476 comparisons, including in the
reported min and max. sum_over_partitions / partitions gives the exact mean.
The independent-uniform benchmark applies only at the 2 percent boundary.
If each account's volume modulo 50 is independent and uniform, then both an
individual remainder and the remainder of their sum have mean 24.5. This
implies 0.49*(accounts-1) expected units of undated reserve per comparison.
It is an arithmetic reference unconditional on the realized total volume.

scale_econ_granularity.csv holds the ten accounts fixed and lets each physical
slot be supplied in k equal pieces without changing the original L_t. Totals
in pieces divided by k give the original-unit figures. Both files aggregate
all periods and departments. No raw daily data or store records are exported.
"""

import argparse
from itertools import combinations
from math import comb, factorial
from pathlib import Path

from replicate import load_panel, planned
from service import flow_min
from study import RESULTS, read, save

N = 10
STORES = tuple(range(N))
ACCOUNTS = (1, 2, 5, 10)
SUBDIVISIONS = (1, 2, 5, 10, 25, 50)
SCENARIOS = {200: "base", 190: "spare10"}


def groupings(remaining, size):
    """Emit every partition once. The next group contains the first unused index."""
    if not remaining:
        yield ()
        return
    first, *rest = remaining
    for others in combinations(rest, size - 1):
        mask = (1 << first) + sum(1 << i for i in others)
        for groups in groupings(tuple(i for i in rest if i not in others), size):
            yield (mask, *groups)


def subsets(values):
    """Subset sums indexed by a bit mask of store indices."""
    sums = [0]
    for v in values:
        sums.extend([v + x for x in sums])
    return sums


def max_proper_deficit(rows, losses):
    """Index by the complement of the source-side store set in each cut."""
    allowances = subsets(sum(column) // 50 for column in zip(*rows, strict=True))
    deficit = [a - allowances[-1] for a in allowances]
    for day, short in zip(rows, losses, strict=True):
        if short:
            for i, outside in enumerate(subsets(day)):
                if short > outside:
                    deficit[i] += short - outside
    assert deficit[0] == sum(losses) - allowances[-1] and deficit[-1] == 0
    return max(deficit[1:-1])


def formula_check():
    """A sharp bound for separate accounts need not be sharp after grouping."""
    rows = [[75, 0, 0], [0, 75, 0], [0, 0, 75]]
    losses = planned(rows, 200)
    assert losses == [1, 2, 1]
    assert flow_min(rows, losses, [1, 1, 1]) == 1
    assert max_proper_deficit(rows, losses) == 1
    combined = [[75, 0], [0, 75], [75, 0]]
    assert sum(losses) == 3 + 1
    assert max_proper_deficit(combined, losses) == flow_min(combined, losses, [3, 1]) == 1


def trial(rows, bp, reference, partitions, totals, active, pieces):
    losses = planned(rows, bp)
    lost = sum(losses)
    volumes = list(map(sum, zip(*rows, strict=True)))
    assert lost == int(reference["planned"]) == sum(volumes) * bp // 10000
    assert sum(volumes) == int(reference["units"])
    worst = max_proper_deficit(rows, losses)
    if worst > 0:
        raise ValueError("A proper cut has positive deficit. Group-specific flow tests are needed.")
    allowance = [d // 50 for d in volumes]
    reserve = max(0, lost - sum(allowance))
    assert reserve == flow_min(rows, losses, allowance)
    if bp == 200:
        assert reserve == int(reference["end_total"])
    # The full set and the empty set have nonpositive deficits with divisible slots.
    assert 50 * lost <= sum(volumes)
    for k in SUBDIVISIONS:
        necessary = max(0, k * lost - sum(k * d // 50 for d in volumes))
        assert necessary <= k * reserve
        if k == 50:
            assert necessary == 0
        pieces[k] += necessary

    # Spot-check one subdivision and one grouping of each size by direct flow.
    k = SUBDIVISIONS[int(reference["block"]) % len(SUBDIVISIONS)]
    cap = [k * d // 50 for d in volumes]
    scaled = [[k * d for d in day] for day in rows]
    assert flow_min(scaled, [k * v for v in losses], cap) == max(0, k * lost - sum(cap))
    all_caps = [v // 50 for v in subsets(volumes)]
    for m, choices in partitions.items():
        minima = [max(0, lost - sum(all_caps[g] for g in groups)) for groups in choices]
        assert max(minima) <= reserve and (m != 10 or minima == [reserve])
        pos = lost % len(choices)
        selected = choices[pos]
        merged = [
            [sum(d for i, d in enumerate(day) if g & (1 << i)) for g in selected] for day in rows
        ]
        assert flow_min(merged, losses, [all_caps[g] for g in selected]) == minima[pos]
        if bp == 200:
            # At the boundary, every partition has nonnegative full-set deficit.
            # Cross-check enumeration by a second, subset-based expectation.
            n = N // m
            caps = sum(all_caps[g] for g in range(1 << N) if g.bit_count() == n)
            assert sum(minima) * comb(N, n) == len(choices) * (lost * comb(N, n) - m * caps)
        for j, value in enumerate(minima):
            totals[m][j] += value
            active[m] += int(value > 0)
    return sum(volumes), lost, worst


def process(panel, bp, references, partitions):
    totals = {m: [0] * len(choices) for m, choices in partitions.items()}
    active = dict.fromkeys(ACCOUNTS, 0)
    pieces = dict.fromkeys(SUBDIVISIONS, 0)
    stats = []
    for block in range(1, 69):
        offset = 9 + (block - 1) * 28
        for dept, series in panel.items():
            ref = references[block, dept, SCENARIOS[bp]]
            rows = series[offset : offset + 28]
            stats.append(trial(rows, bp, ref, partitions, totals, active, pieces))
    n = len(stats)
    assert n == 476
    volumes, losses, deficits = zip(*stats, strict=True)
    total = sum(volumes)
    assert total == 65_434_799 and pieces[1] == totals[10][0]
    common = {
        "shortage_bp": bp,
        "comparisons": n,
        "total_units": total,
        "planned": sum(losses),
        "proper_cuts_checked": n * ((1 << N) - 2),
        "max_proper_deficit": max(deficits),
    }
    summaries = []
    for m, values in totals.items():
        size = N // m
        count = len(values)
        assert count == factorial(N) // (factorial(m) * factorial(size) ** m)
        mean = sum(values) / count
        summaries.append(
            {
                **common,
                "accounts": m,
                "stores_per_account": size,
                "partitions": count,
                "sum_over_partitions": sum(values),
                "mean_reserve": mean,
                "min_fixed": min(values),
                "max_fixed": max(values),
                "mean_comparisons_positive": active[m] / count,
                "mean_per_million_units": mean * 1e6 / total,
                "divisible_reserve": 0,
                "uniform_residue_benchmark": n * 49 * (m - 1) / 100 if bp == 200 else "",
            }
        )
    granularity = [
        {
            "shortage_bp": bp,
            "accounts": N,
            "pieces_per_slot": k,
            "reserve_pieces": v,
            "reserve_slots": v / k,
            "per_million_units": v / k * 1e6 / total,
        }
        for k, v in pieces.items()
    ]
    return summaries, granularity


def main(path):
    if not __debug__:
        raise RuntimeError("Run without -O so the audit checks execute.")
    formula_check()
    panel = load_panel(path)
    refs = {
        (int(r["block"]), r["dept"], r["scenario"]): r
        for r in read(RESULTS / "m5.csv")
        if r["scope"] == "department"
    }
    partitions = {m: list(groupings(STORES, N // m)) for m in ACCOUNTS}
    first, second = [], []
    for bp in SCENARIOS:
        summary, granularity = process(panel, bp, refs, partitions)
        first.extend(summary)
        second.extend(granularity)
    assert [r["max_proper_deficit"] for r in first] == [-2] * 8
    assert [r["sum_over_partitions"] for r in first] == [0, 28757, 876855, 2104, 0, 0, 0, 3]
    assert [r["reserve_pieces"] for r in second] == [2104, 1808, 988, 381, 66, 0, 3, 0, 0, 0, 0, 0]
    save("scale_econ", first)
    save("scale_econ_granularity", second)
    print("Verified", sum(len(v) for v in partitions.values()), "fixed partitions per comparison.")
    print("For each supply level checked", first[0]["proper_cuts_checked"], "proper store cuts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reproduce the fixed-volume account comparison.")
    parser.add_argument("panel", type=Path, help="Local M5 panel built by research/m5/extract.py")
    main(parser.parse_args().panel)
