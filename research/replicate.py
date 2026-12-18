"""Matched M5 tests pre-specified in m5/design.md. Supply the verified local panel."""

import argparse
import csv
from collections import defaultdict
from functools import partial
from itertools import accumulate, pairwise
from math import lcm
from pathlib import Path

from m5.extract import DATES, DEPTS, STORES, check
from service import allocate, audit, flow_min, prefix_min, schedule
from study import panel, peak, save

TESTS = {"base": 200, "spare10": 190, "spare50": 150, "reverse": 200, "exact": 200}


def load_panel(path):
    print(check(path.read_bytes()))
    series = {d: [[0] * 10 for _ in range(1941)] for d in DEPTS}
    times = {key: i for i, key in enumerate(DATES)}
    with path.open(newline="") as file:
        for r in csv.DictReader(file):
            series[r["dept"]][times[r["date"]]][STORES.index(r["store"])] = int(r["units"])
    return series


def planned(rows, bp):
    if bp == 200:
        return schedule(rows)
    cumulative = [0] + [v * bp // 10000 for v in accumulate(map(sum, rows))]
    return [b - a for a, b in pairwise(cumulative)]


def exact_share(rows, budgets):
    """Use a common denominator for the cumulative daily entitlements, with no floating-point ties."""
    n = len(rows[0])
    den = lcm(*(v for v in map(sum, rows) if v))
    credit = [0] * n
    result = []
    for ds, short in zip(rows, budgets, strict=True):
        today = [0] * n
        volume = sum(ds)
        if volume:
            increment = short * (den // volume)
            credit = [past + increment * x for past, x in zip(credit, ds)]
            for _ in range(short):
                i = max((i for i in range(n) if today[i] < ds[i]), key=lambda j: (credit[j], j))
                credit[i] -= den
                today[i] += 1
        assert sum(credit) == 0 and sum(today) == short
        result.append(today)
    return result


def floors(rows, budgets, cumulative):
    """Necessary reserve bounds after pooling unused allowances across accounts on each date."""
    total = [0] * len(rows[0])
    checks = []
    for t, ds in enumerate(rows, 1):
        total = [a + b for a, b in zip(total, ds)]
        if cumulative or t == len(rows):
            checks.append((t, sum(d // 50 for d in total)))
    lower = max([0] + [sum(budgets[:t]) - safe for t, safe in checks])
    k = peak(budgets, lambda b: max([0] + [sum(b[:t]) - safe for t, safe in checks]))
    return lower, k


def optimal(rows, budgets, cumulative):
    lower, k = floors(rows, budgets, cumulative)
    safe = [sum(c) // 50 for c in zip(*rows)]
    solve = partial(prefix_min, rows) if cumulative else partial(flow_min, rows, safe=safe)
    try:
        extra = solve(budgets, peak=k)
    except ValueError as exc:
        if str(exc) != "Daily standby capacity is insufficient":
            raise
        k = peak(budgets, solve)
        extra = solve(budgets, peak=k)
    assert extra >= lower
    return extra, k


def summary(rows, budgets, scenario):
    ds = list(map(sum, zip(*rows)))
    out = {
        "n": sum(d > 0 for d in ds),
        "units": sum(ds),
        "planned": sum(budgets),
        "allowance": sum(d // 50 for d in ds),
        "empty_days": sum(sum(r) == 0 for r in rows),
        "empty_cells": sum(r.count(0) for r in rows),
    }
    for rule in ("daily", "carry"):
        if rule == "carry" and scenario == "exact":
            losses = exact_share(rows, budgets)
        else:
            losses = allocate(rows, budgets, rule, reverse=scenario == "reverse")
        lost = list(map(sum, zip(*losses)))
        s = audit(ds, lost)
        assert s["lost"] == out["planned"]
        out[rule + "_failed"] = s["failed"]
        out[rule + "_repair"] = s["reserve"]
        out[rule + "_worst"] = s["worst"]
        unused = sum(max(0, d // 50 - x) for d, x in zip(ds, lost))
        out[rule + "_unused"] = unused
        out[rule + "_deep"] = s["reserve"] - s["failed"]
        assert s["reserve"] == out["planned"] - out["allowance"] + unused
        added = out[rule + "_deep"]
        assert s["failed"] == out["planned"] - out["allowance"] + unused - added
        # Match the decomposition R = H + number of excess units after each first breach.
        assert s["reserve"] - s["failed"] == sum(max(x - d // 50 - 1, 0) for x, d in zip(lost, ds))
    saved = out["daily_unused"] - out["carry_unused"]
    deep = out["daily_deep"] - out["carry_deep"]
    assert out["carry_failed"] - out["daily_failed"] == deep - saved
    assert (deep > saved > 0) == (
        out["carry_failed"] > out["daily_failed"] and out["carry_repair"] < out["daily_repair"]
    )
    extra_fields = (
        "guard_total",
        "guard_peak",
        "end_total",
        "end_peak",
        "prefix_total",
        "prefix_peak",
        "end_lb",
        "end_peak_lb",
        "prefix_lb",
        "prefix_peak_lb",
    )
    out.update(dict.fromkeys(extra_fields, ""))
    if scenario == "base":
        guard = allocate(rows, budgets, "guard")
        buys = [b - sum(v) for b, v in zip(budgets, guard)]
        out["guard_total"], out["guard_peak"] = sum(buys), max(buys)
        for tag, flag in (("end", False), ("prefix", True)):
            out[tag + "_lb"], out[tag + "_peak_lb"] = floors(rows, budgets, flag)
            out[tag + "_total"], out[tag + "_peak"] = optimal(rows, budgets, flag)
        assert out["guard_total"] >= out["prefix_total"] >= out["end_total"]
        assert out["guard_peak"] >= out["prefix_peak"] >= out["end_peak"]
    return out


def scenario_rows(series):
    for j in range(69):
        offset = 9 + 28 * j
        dates = {"block": j + 1, "start": DATES[offset], "end": DATES[offset + 27]}
        sections = {k: v[offset : offset + 28] for k, v in series.items()}
        pooled = [[sum(row) for row in zip(*day)] for day in zip(*sections.values())]
        for test, bp in TESTS.items():
            budgets = {k: planned(v, bp) for k, v in sections.items()}
            for dept, rows in sections.items():
                yield {
                    "scenario": test,
                    "scope": "department",
                    "dept": dept,
                    **dates,
                    **summary(rows, budgets[dept], test),
                }
            if test == "base":
                # In the matched alternative the physical daily shortage stays fixed.
                for scope, b in (
                    ("matched", list(map(sum, zip(*budgets.values())))),
                    ("pooled", planned(pooled, bp)),
                ):
                    yield {
                        "scenario": test,
                        "scope": scope,
                        "dept": "ALL",
                        **dates,
                        **summary(pooled, b, test),
                    }
        if (j + 1) % 10 == 0:
            print("Finished block", j + 1, flush=True)


def original():
    days, _, rows = panel()
    snapshots = []
    for test, bp in TESTS.items():
        snapshots.append({"scenario": test, **summary(rows, planned(rows, bp), test)})
    save("original_checks", snapshots)
    assert len(days) == 28
    offsets = []
    for j in range(28):
        mat = rows[j:] + rows[:j]
        s = summary(mat, schedule(mat), "base")
        offsets.append({"start": days[j], "offset": j, **s})
    save("rotation_peaks", offsets)
    assert (
        sum(
            r["guard_total"] == r["prefix_total"] and r["guard_peak"] == r["prefix_peak"]
            for r in offsets
        )
        == 25
    )


def comparisons(trials):
    groups = defaultdict(list)
    for r in trials:
        part = "main" if int(r["block"]) <= 68 else "last"
        groups[(part, r["scenario"], r["scope"], r["dept"])].append(r)
        if r["scope"] == "department":
            groups[(part, r["scenario"], r["scope"], "ALL")].append(r)
    for (part, test, scope, dept), rows in groups.items():

        def count(col, data=rows):
            return sum(int(r[col]) for r in data)

        dh = [int(r["carry_failed"]) - int(r["daily_failed"]) for r in rows]
        dr = [int(r["carry_repair"]) - int(r["daily_repair"]) for r in rows]
        dw = [float(r["carry_worst"]) - float(r["daily_worst"]) for r in rows]
        fields = [
            "n",
            "units",
            "planned",
            "empty_days",
            "empty_cells",
            "allowance",
            "daily_unused",
            "carry_unused",
            "daily_deep",
            "carry_deep",
            "daily_failed",
            "daily_repair",
            "carry_failed",
            "carry_repair",
        ]
        out = {
            "sample": part,
            "scenario": test,
            "scope": scope,
            "dept": dept,
            "pairs": len(rows),
            **{k: count(k) for k in fields},
        }
        for name, changes in (("H", dh), ("R", dr), ("worst", dw)):
            out[name + "_lt"] = sum(v < 0 for v in changes)
            out[name + "_eq"] = changes.count(0)
            out[name + "_gt"] = sum(v > 0 for v in changes)
        out["reversal"] = sum(h > 0 and d < 0 for h, d in zip(dh, dr))
        out["carry_flat"] = sum(
            int(r["carry_unused"]) == 0 and int(r["carry_deep"]) == 0 for r in rows
        )
        out["avoided_per_million"] = -sum(dr) * 1e6 / count("units")
        for col in (
            "end_total",
            "end_peak",
            "prefix_total",
            "prefix_peak",
            "guard_total",
            "guard_peak",
        ):
            out[col] = count(col) if test == "base" else ""
        for a, b, k in (
            ("guard_total", "prefix_total", "guard_total_opt"),
            ("guard_peak", "prefix_peak", "guard_peak_opt"),
            ("prefix_total", "prefix_lb", "prefix_floor"),
            ("prefix_peak", "prefix_peak_lb", "prefix_peak_floor"),
            ("end_total", "end_lb", "end_floor"),
            ("end_peak", "end_peak_lb", "end_peak_floor"),
        ):
            out[k] = sum(r[a] == r[b] for r in rows) if test == "base" else ""
        out["guard_joint_opt"] = (
            sum(
                r["guard_total"] == r["prefix_total"] and r["guard_peak"] == r["prefix_peak"]
                for r in rows
            )
            if test == "base"
            else ""
        )
        yield out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", nargs="?", type=Path, help="Local M5 panel built by m5/extract.py")
    args = parser.parse_args()
    original()
    if args.panel:
        trials = list(scenario_rows(load_panel(args.panel)))
        assert len(trials) == 69 * (7 * len(TESTS) + 2)
        save("m5", trials)
        save("m5_summary", list(comparisons(trials)))
