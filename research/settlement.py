"""Ex post pooling of delivery scores. No route or product outcomes are exported.

Usage: python research/settlement.py from project root, no network or optional packages.
The source is the unchanged USAID SCMS release documented in docs/delivery-source.md.
"""

import csv
import hashlib
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from math import comb, fsum
from random import Random
from statistics import mean, stdev

from study import ROOT, save

RAW = ROOT.parent / "src" / "factory_twin" / "fixtures" / "deliveries.csv"
TARGETS = (80, 85, 90, 95, 98, 99, 100)


def records():
    assert (
        hashlib.sha256(RAW.read_bytes()).hexdigest()
        == "c9ca9530539e7dbf37b377f3fcd383e1faa81c8e41c707e280b20a485508a537"
    )
    cells = defaultdict(set)
    with RAW.open(encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 1):

            def day(k, row=r):
                return datetime.strptime(row[k], "%d-%b-%y").date()

            cells[r["asn/dn #"]].add(
                (
                    r["country"],
                    r["shipment mode"],
                    day("scheduled delivery date"),
                    day("delivered to client date"),
                )
            )
    assert (i, len(cells)) == (10324, 7030)
    out = []
    for group in cells.values():
        if len(group) > 1:
            assert len({r[2] for r in group}) > 1
            continue
        country, mode, due, actual = next(iter(group))
        assert country and due.year <= 2015 and actual.year <= 2015
        out.append((due.year, due.month, country, mode, (actual - due).days))
    assert len(out) == 7020 and sum(delay > 0 for *_, delay in out) == 798
    return out


def permute(n, k, m):
    """Distribution of # marked in m draws without replacement."""
    den = comb(n, m)
    return {
        i: comb(k, i) * comb(n - k, m - i) / den for i in range(max(0, m + k - n), min(k, m) + 1)
    }


def null_scores(lines, fine):
    cells = defaultdict(list)
    for month, country, mode, late in lines:
        cells[(month, mode) if fine else (0, "")].append((country, late))
    pmf = {}
    for group in cells.values():
        n = len(group)
        k = sum(x for _, x in group)
        for country, num in Counter(c for c, _ in group).items():
            current = defaultdict(float)
            for x, prob in permute(n, k, num).items():
                for previous, p in pmf.get(country, {0: 1}).items():
                    current[x + previous] += prob * p
            pmf[country] = current
    assert all(abs(fsum(d.values()) - 1) < 1e-10 for d in pmf.values())
    assert (
        abs(fsum(x * p for d in pmf.values() for x, p in d.items()) - sum(r[-1] for r in lines))
        < 1e-8
    )
    return pmf


def decompose(obs, target):
    safe = {key: (100 - target) * n // 100 for key, (n, k) in obs.items()}
    difference = [k - safe[key] for key, (_, k) in obs.items()]
    lost = sum(k for n, k in obs.values())
    units = sum(n for n, k in obs.values())
    global_safe = (100 - target) * units // 100
    before = sum(max(x, 0) for x in difference)
    after = max(lost - global_safe, 0)
    unused = sum(max(-x, 0) for x in difference)
    offset = min(before, unused)
    rounding = min(global_safe - sum(safe.values()), before - offset)
    assert before - after == offset + rounding and rounding >= 0
    return {
        "shipments": units,
        "late": lost,
        "accounts": len(obs),
        "failed": sum(x > 0 for x in difference),
        "separate": before,
        "pooled": after,
        "offset": offset,
        "rounding": rounding,
        "reduction": before - after,
    }


def audit(data, grace):
    years = defaultdict(list)
    for year, month, country, mode, days in data:
        years[year].append((month, country, mode, days > grace))
    for year, lines in sorted(years.items()):
        n = Counter(r[1] for r in lines)
        k = Counter(r[1] for r in lines if r[3])
        obs = {c: (v, k[c]) for c, v in n.items()}
        pools = [null_scores(lines, fine) for fine in (False, True)]
        for t in TARGETS:
            scores = decompose(obs, t)
            for name, pool in zip(("year_null", "month_mode_null"), pools, strict=True):
                scores[name] = (
                    fsum(
                        p * max(0, i - (100 - t) * n[c] // 100)
                        for c, dist in pool.items()
                        for i, p in dist.items()
                    )
                    - scores["pooled"]
                )
            yield {"year": year, "target": t, "grace": grace, **scores}


def check_toy():
    # Directly enumerate every assignment with a fixed number of late deliveries.
    for n in range(1, 9):
        for k in range(n + 1):
            for m in range(1, n + 1):
                truth = Counter(sum(j < m for j in events) for events in combinations(range(n), k))
                assert permute(n, k, m) == {i: q / comb(n, k) for i, q in truth.items()}
    toy = [
        (1, "A", "Air", True),
        (1, "B", "Air", False),
        (2, "A", "Road", True),
        (2, "B", "Road", False),
    ]
    assert null_scores(toy, True)["A"] == {0: 0.25, 1: 0.5, 2: 0.25}


def reference_intervals(data, results):
    """Reference dispersion conditional on year, scheduled month and transport mode."""
    groups = defaultdict(list)
    sizes = Counter()
    for year, month, country, mode, days in data:
        groups[year, month, mode].append(((year, country), days > 0))
        sizes[year, country] += 1
    cells = [([v[0] for v in cell], sum(v[1] for v in cell)) for cell in groups.values()]
    base = [r for r in results if r["sample"] == "all" and r["grace"] == 0]
    scores = {t: [] for t in TARGETS}
    gen = Random(1701)
    allowances = {
        x["target"]: [(100 - x["target"]) * n // 100 for n in sizes.values()] for x in base
    }
    repetitions = 10000
    for _ in range(repetitions):
        late = Counter()
        for keys, k in cells:
            if k:
                late.update(gen.sample(keys, k))
        counts = [late[key] for key in sizes]
        assert sum(counts) == 798
        for row in base:
            t = row["target"]
            loss = sum(k - a for k, a in zip(counts, allowances[t]) if k > a)
            scores[t].append(loss - row["pooled"])
    for row in base:
        t = row["target"]
        s = sorted(scores[t])
        assert abs(mean(s) - row["month_mode_null"]) <= 6 * stdev(s) / 100 + 1e-8
        yield {
            "target": t,
            "replications": repetitions,
            "seed": 1701,
            "average": mean(s),
            "sd": stdev(s),
            "p025": s[249],
            "p975": s[9749],
            "observed": row["reduction"],
            "ge_observed": sum(x >= row["reduction"] for x in s),
        }


if __name__ == "__main__":
    check_toy()
    data = records()
    all_years = [r for g in (0, 1, 7) for r in audit(data, g)]
    save("econ_ship_years", all_years)
    results = []
    for g in (0, 1, 7):
        for full in (True, False):
            for t in TARGETS:
                parts = [
                    r
                    for r in all_years
                    if r["target"] == t and r["grace"] == g and (full or 2007 <= r["year"] <= 2014)
                ]
                total = {
                    k: sum(r[k] for r in parts)
                    for k in parts[0]
                    if k not in ("year", "target", "grace")
                }
                results.append(
                    {
                        "sample": "all" if full else "interior",
                        "target": t,
                        "grace": g,
                        **total,
                        "above_null": sum(
                            r["reduction"] > r["month_mode_null"] + 1e-8 for r in parts
                        ),
                    }
                )
    save("econ_ship", results)
    save("econ_ship_ref", list(reference_intervals(data, results)))
    with (ROOT / "economics" / "settlement.dat").open("w") as out:
        print("target observed expected offsets rounding", file=out)
        for t in TARGETS:
            row = next(
                r for r in results if r["target"] == t and r["grace"] == 0 and r["sample"] == "all"
            )
            print(
                t,
                row["reduction"],
                round(row["month_mode_null"], 6),
                row["offset"],
                row["rounding"],
                file=out,
            )
    print("Verified 7,020 shipments and both conditional benchmarks.")
