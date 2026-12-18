"""Certify dated feasibility, vary contract scope and price the restricted tariff.

From the project root run python research/economics_test.py /path/to/panel.csv.
Without the panel, run the enumeration checks and rebuild all derived exhibits
from the included aggregate certificates. No prices in this script are observed.
"""

import argparse
from collections import Counter
from itertools import product
from pathlib import Path

from m5.extract import DEPTS
from replicate import load_panel, planned
from service import flow_min
from study import RESULTS, ROOT, panel, read, save

PAPER = ROOT / "economics"


def hall(rows, budgets, allowance):
    """Minimum slack across all nonempty sets for the unrestricted excess simplex."""
    n = len(allowance)
    best = sum(budgets)
    totals = [0] * len(rows)
    safe = 0
    prev = 0
    columns = list(zip(*rows))
    # Gray code changes the membership of only one store per iteration.
    for j in range(1, 1 << n):
        code = j ^ (j >> 1)
        bit = code ^ prev
        i = bit.bit_length() - 1
        sign = 1 if code & bit else -1
        safe += sign * allowance[i]
        totals = [x + sign * y for x, y in zip(totals, columns[i])]
        slack = sum(min(a, b) for a, b in zip(totals, budgets)) - safe
        best = min(best, slack)
        prev = code
    return best


def certify(rows, budgets, a):
    """Check all pure vertices separately by integer max flow."""
    diff = sum(budgets) - sum(a)
    if diff < 0:
        return 0
    return sum(
        flow_min(rows, budgets, [x + diff * (i == j) for j, x in enumerate(a)]) == 0
        for i in range(len(a))
    )


def record(label, block, dept, rows, bp=200, delta=0, timing="regular", all_cuts=False, fixed=None):
    sizes = list(map(sum, zip(*rows)))
    a = [x * bp // 10000 for x in sizes]
    budgets = planned(rows, bp + delta) if fixed is None else fixed
    if timing == "late":
        total = sum(budgets)
        for t in reversed(range(len(rows))):
            budgets[t] = min(total, sum(rows[t]))
            total -= budgets[t]
        assert total == 0
    if timing == "weekly":
        # move losses to each week's final dates, matching the original weekly totals
        for start in range(0, len(rows), 7):
            left = sum(budgets[start : start + 7])
            for t in reversed(range(start, start + 7)):
                budgets[t] = min(left, sum(rows[t]))
                left -= budgets[t]
            assert left == 0
    losses = sum(budgets)
    diff = losses - sum(a)
    base = max(0, losses - sum(sizes) * bp // 10000)
    extra = flow_min(rows, budgets, a)
    assert extra >= max(diff, 0) >= base
    passed = certify(rows, budgets, a) if label in ("main", "last", "march") else None
    h = hall(rows, budgets, a) if all_cuts else None
    if all_cuts:
        assert (h >= diff) == (passed == len(a))
    return {
        "design": label,
        "block": block,
        "dept": dept,
        "days": len(rows),
        "accounts": len(a),
        "units": sum(sizes),
        "short": losses,
        "gap": diff,
        "pooled": base,
        "separate": extra,
        "premium": extra - base,
        "calendar": extra - max(diff, 0),
        "vertices": passed,
        "cut_slack": h,
    }


def certificates(series):
    # All rows are aggregates across stores. An extra block is kept separate.
    for block in range(1, 70):
        start = 9 + 28 * (block - 1)
        for dept in DEPTS:
            rows = series[dept][start : start + 28]
            yield record("main" if block <= 68 else "last", block, dept, rows, all_cuts=True)
            if block > 68:
                continue
            for delta in (-50, -10, -5, -2, -1, 1, 2, 5, 10, 50):
                yield record(f"delta{delta}", block, dept, rows, delta=delta)
            for bp in (50, 100, 500):
                yield record(f"p{bp}", block, dept, rows, bp=bp)
            for timing in ("weekly", "late"):
                yield record(timing, block, dept, rows, timing=timing)
        if block % 10 == 0:
            print("Checked through block", block, flush=True)
    for dept in DEPTS:
        rows = series[dept][9:1913]
        fixed = [v for j in range(0, len(rows), 28) for v in planned(rows[j : j + 28], 200)]
        for length in (7, 14, 56):
            for j in range(0, len(rows), length):
                yield record(
                    f"fixed{length}",
                    j // length + 1,
                    dept,
                    rows[j : j + length],
                    fixed=fixed[j : j + length],
                )
    for length in (7, 14, 56):
        for j in range(1904 // length):
            off = 9 + length * j
            for dept in DEPTS:
                yield record(f"days{length}", j + 1, dept, series[dept][off : off + length])
    yield record("march", 1, "ALL", panel()[2])


def earnings(e, u, b):
    # Gain relative to restoring all e slots, measured in units of d.
    return u * e - b - e * (e - 1) // 2 if e else 0


def optimize(e, u, b):
    values = [0]
    for j in range(1, e + 1):
        values.append(
            max(values[j - 1], max(earnings(m, u, b) + values[j - m] for m in range(1, j + 1)))
        )
    return values[e]


def check():
    # Exhaustive integer allocation and cut checks for two stores and two dates.
    for x in product(range(3), repeat=4):
        rows = [x[:2], x[2:]]
        for budgets in product(*(range(1 + sum(day)) for day in rows)):
            options = [
                [(i, t - i) for i in range(t + 1) if i <= day[0] and t - i <= day[1]]
                for t, day in zip(budgets, rows)
            ]
            attainable = {(x1 + y1, x2 + y2) for (x1, x2), (y1, y2) in product(*options)}
            for a in product(*(range(1 + sum(d) // 2) for d in zip(*rows))):
                e = sum(budgets) - sum(a)
                if e < 0:
                    continue
                truth = all((a[0] + j, a[1] + e - j) in attainable for j in range(e + 1))
                assert truth == (hall(rows, budgets, a) >= e) == (certify(rows, budgets, a) == 2)
    for u, b in product([0, 1.5, 2, 3], range(5)):
        for e in range(1, 8):
            # Enumerate unordered partitions, allowing unused budget for reserve.
            def gains(remaining, limit, u=u, b=b):
                yield 0
                for m in range(1, min(remaining, limit) + 1):
                    for y in gains(remaining - m, m):
                        yield earnings(m, u, b) + y

            assert optimize(e, u, b) == max(gains(e, e))
    # Exhaust both sides of Proposition 3, including exact indifference boundaries.
    from fractions import Fraction

    problems = 0
    for e in range(2, 11):
        for half in range(2 * (e**2 // 4 + 2) + 1):
            b = Fraction(half, 2)
            stop = min(b / m + Fraction(m - 1, 2) for m in range(1, e + 1))
            for u in (
                stop - Fraction(1, 100),
                stop,
                stop + Fraction(1, 100),
                e - 1,
                e - Fraction(3, 2),
                e,
            ):
                feasible = u <= stop or (b >= e**2 // 4 and u >= e - 1)
                exact = optimize(e, u, b) == max(0, earnings(e, u, b))
                assert feasible == exact
                problems += 1
    print(f"Independent enumeration and {problems} tariff boundary checks passed.")


def report():
    records = read(RESULTS / "econ_certificates.csv")
    groups = {}
    for row in records:
        groups.setdefault(row["design"], []).append(row)
    summary = []
    for label, group in groups.items():

        def count(key, data=group):
            return sum(int(r[key]) for r in data)

        summary.append(
            {
                "design": label,
                "samples": len(group),
                "units": count("units"),
                "pooled": count("pooled"),
                "separate": count("separate"),
                "premium": count("premium"),
                "positive": sum(int(x["premium"]) > 0 for x in group),
                "calendar": count("calendar"),
                "calendar_positive": sum(int(x["calendar"]) > 0 for x in group),
                "per_million": 1e6 * count("premium") / count("units"),
            }
        )
    save("econ_design", summary)
    core = groups["main"]
    assert len(core) == 476 and len(groups["last"]) == 7
    pairs = {
        (r["block"], r["dept"]): r
        for r in read(RESULTS / "m5.csv")
        if r["scope"] == "department" and r["scenario"] == "base"
    }
    for r in core + groups["last"]:
        ref = pairs[r["block"], r["dept"]]
        assert r["short"] == ref["planned"] and r["separate"] == ref["end_total"]
        assert r["vertices"] == "10" and r["cut_slack"] == r["gap"]
        for rule in ("daily", "carry"):
            excess = int(ref[rule + "_repair"])
            available = int(ref[rule + "_unused"])
            assert excess - int(r["pooled"]) == (excess - int(r["separate"])) + int(r["premium"])
            assert excess - int(r["separate"]) == min(excess, available) - int(r["calendar"])
    print("March vertices", groups["march"][0]["vertices"])
    states = Counter(int(r["gap"]) for r in core)
    print("Burdens", states)
    assert sum(e * n for e, n in states.items()) == 2104
    comparisons = []
    for b in (0, 1, 2, 3, 4):
        for half in range(13):
            u = half / 2
            pay = {e: earnings(e, u, b) for e in states}
            efficient = sum(n * optimize(e, u, b) for e, n in states.items())
            informed = sum(n * max(0, pay[e]) for e, n in states.items())
            choices = [sum(n * pay[e] for e, n in states.items() if e > cut) for cut in range(8)]
            best = max(choices)
            assert efficient >= informed >= best >= 0
            comparisons.append(
                {
                    "b": b,
                    "u": u,
                    "full": efficient,
                    "state": informed,
                    "uniform": best,
                    "cutoff": choices.index(best),
                    "sorting": informed - best,
                    "concentration": efficient - informed,
                    "regret": efficient - best,
                }
            )
    save("econ_cost", comparisons)
    save(
        "econ_states",
        [
            {"e": k, "n": n, "one": earnings(k, 2, 2), "optimal": optimize(k, 2, 2)}
            for k, n in sorted(states.items())
        ],
    )
    print("Optimal gains at b=u=2", next(r for r in comparisons if r["b"] == r["u"] == 2))
    with (PAPER / "frontier.dat").open("w") as f:
        print("u full state uniform", file=f)
        for r in comparisons:
            if r["b"] == 2:
                print(r["u"], *[r[k] / len(core) for k in ("full", "state", "uniform")], file=f)
    with (PAPER / "supply.dat").open("w") as f:
        print("delta premium pooled separate", file=f)
        for v in (-10, -5, -2, -1, 0, 1, 2, 5, 10):
            entry = next(r for r in summary if r["design"] == (f"delta{v}" if v else "main"))
            print(v, *[entry[k] / len(core) for k in ("premium", "pooled", "separate")], file=f)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("panel_path", nargs="?", type=Path)
    opt = args.parse_args()
    check()
    if opt.panel_path:
        save("econ_certificates", list(certificates(load_panel(opt.panel_path))))
    report()
