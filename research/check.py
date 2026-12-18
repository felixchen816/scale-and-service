"""Read-only checks for the service study. Run with python research/check.py.

Only the functions under test come from the study. The small-instance oracle
enumerates physical allocations, and the March replay starts from coverage.csv.
"""

import csv
from collections import Counter, defaultdict
from fractions import Fraction
from functools import partial
from itertools import product
from pathlib import Path

from service import bounds, flow_min, prefix_min
from study import peak

ROOT = Path(__file__).resolve().parent


def check_bounds():
    """Compare every possible loss total with all store-level splits of that total."""
    cases = allocations = 0
    for n in range(1, 5):
        for demand in product(range(1, 5), repeat=n):
            for target in range(1, 101):
                failed = [set() for _ in range(sum(demand) + 1)]
                for lost in product(*(range(d + 1) for d in demand)):
                    count = sum(100 * (d - x) < target * d for d, x in zip(demand, lost))
                    failed[sum(lost)].add(count)
                    allocations += 1
                for total, counts in enumerate(failed):
                    expected = min(counts), max(counts)
                    assert bounds(demand, total, target) == expected, (demand, total, target)
                    cases += 1
    print(f"Bounds passed for {cases:,} cases across {allocations:,} loss allocations.")


def brute_force(rows, shortages, target):
    """Minimize total and largest single-day rescue, each under two service contracts."""
    daily = []
    for row, short in zip(rows, shortages):
        # Any shortfall left unassigned to a store must be rescued on that day.
        options = product(*(range(min(d, short) + 1) for d in row))
        daily.append([(x, short - sum(x)) for x in options if sum(x) <= short])
    best = [sum(shortages)] * 4
    for choice in product(*daily):
        losses, rescue = zip(*choice)
        passes = []
        for end in range(1, len(rows) + 1):
            passes.append(
                all(
                    100 * (sum(d) - sum(x)) >= target * sum(d)
                    for d, x in zip(zip(*rows[:end]), zip(*losses[:end]))
                )
            )
        if passes[-1]:
            best[0] = min(best[0], sum(rescue))
            best[1] = min(best[1], max(rescue))
            if all(passes):
                best[2] = min(best[2], sum(rescue))
                best[3] = min(best[3], max(rescue))
    return best


def check_flows():
    targets = (1, 25, 33, 50, 67, 75, 90, 100)
    # Exhaustive small grids, plus two grids straddling a one-unit allowance.
    grids = [
        (2, 2, range(3), 4, targets),
        (2, 3, range(2), 3, targets),
        (3, 2, range(2), 2, targets),
        (2, 2, (0, 1, 49, 50), 2, (98,)),
        (2, 2, (0, 1, 99, 100), 2, (99,)),
    ]
    cases = 0
    for days, stores, values, cap, rates in grids:
        for rows in product(product(values, repeat=stores), repeat=days):
            for short in product(*(range(min(cap, sum(row)) + 1) for row in rows)):
                for q in rates:
                    # Minimum units that must be served, rounded upward.
                    safe = [sum(c) - (q * sum(c) + 99) // 100 for c in zip(*rows)]
                    expected = brute_force(rows, short, q)
                    for i, solver in enumerate(
                        (partial(flow_min, rows, safe=safe), partial(prefix_min, rows, target=q))
                    ):
                        total, limit = expected[2 * i : 2 * i + 2]
                        case = (rows, short, q, i)
                        assert solver(short) == total, case
                        assert peak(short, solver) == limit, case
                        assert solver(short, peak=limit) == total, case
                    cases += 1
    print(f"Minimum total and daily reserve passed for both contracts on {cases:,} cases each.")


def table(name, *keys, march=False):
    """Index by natural key so duplicates and missing rows cannot cancel out."""
    result = {}
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if march and row["sample"] != "March":
                continue
            key = tuple(row[k] for k in keys)
            assert key not in result, (name, key)
            result[key] = row
    return result


def compare(row, **expected):
    """Check exact counts and allow half a unit at the last exported decimal place."""
    for name, value in expected.items():
        tolerance = 0 if isinstance(value, int) else Fraction(1, 20_000_000)
        assert abs(Fraction(row[name]) - value) <= tolerance, (row, name, value)


def assign(rule, day, budget, volume, lost):
    if rule == "daily":
        # Apportion the missing units directly. Serving the lowest IDs first
        # on tied remainders is equivalent to losing the highest IDs first.
        shares = {s: Fraction(d * budget, day.total()) for s, d in day.items()}
        result = Counter({s: int(v) for s, v in shares.items()})
        order = sorted(day, key=lambda s: (shares[s] % 1, s), reverse=True)
        result.update(order[: budget - result.total()])
        return result
    # Rank every requested unit at once by its marginal claim. For the guard
    # remove units that would break that store's running 98% service floor.
    tickets = [(volume[s] - 50 * (lost[s] + j), s) for s, d in day.items() for j in range(1, d + 1)]
    feasible = sorted((t for t in tickets if rule == "carry" or t[0] >= 0), reverse=True)
    return Counter(s for _, s in feasible[:budget])


def feasible_failures(volumes, limit):
    """Dynamic programming over the March loss totals without a sorting formula.

    Bit k in possible[x] means some allocation of x losses leaves k stores below 98%.
    Start with no stores and zero losses. Add one store at a time, trying each
    possible loss at that store up to the remaining budget.
    """
    possible = [1] + [0] * limit
    for d in volumes:
        updated = [0] * (limit + 1)
        for used, counts in enumerate(possible):
            for x in range(min(d, limit - used) + 1):
                failed = 100 * (d - x) < 98 * d
                updated[used + x] |= counts << failed
        possible = updated
    return possible


def check_march():
    source = table("retail/coverage.csv", "date", "store")
    stores = sorted({s for _, s in source})
    days = [f"2026-03-{d:02}" for d in range(1, 29)]
    ledger = table("results/ledger.csv", "rule", "date", "store")
    details = table("results/stores.csv", "rule", "store", march=True)
    summaries = table("results/service.csv", "rule", march=True)
    assert (len(stores), len(ledger), len(details), len(summaries)) == (40, 3360, 120, 3)
    totals = [sum(int(source[t, s]["all_item_units"]) for t in days) for s in stores]
    outcomes = feasible_failures(totals, 236)
    expected = {"daily": (14, 75), "carry": (21, 21), "guard": (0, 0)}
    for rule in ("daily", "carry", "guard"):
        volume, lost = Counter(), Counter()
        extras = []
        for date in days:
            day = Counter({s: int(source[date, s]["all_item_units"]) for s in stores})
            before = volume.total() // 50
            volume.update(day)
            budget = volume.total() // 50 - before
            today = assign(rule, day, budget, volume, lost)
            lost.update(today)
            extra = budget - today.total()
            extras.append(extra)
            for s in stores:
                row = ledger[rule, date, s]
                assert row["sample"] == "March" and 0 <= today[s] <= day[s]
                assert rule != "guard" or lost[s] * 50 <= volume[s]
                compare(
                    row,
                    units=day[s],
                    lost=today[s],
                    day_budget=budget,
                    day_extra=extra,
                    cumulative_units=volume[s],
                    cumulative_lost=lost[s],
                )
            if date == "2026-03-05":
                # Through day 5 any prefix-feasible policy must rescue at least 38-15.
                assert (volume.total(), sum(d // 50 for d in volume.values())) == (1907, 15)
        assert extras == ([9, 5, 3, 4, 2] + [0] * 23 if rule == "guard" else [0] * 28)
        # Month-end lower bound is 236-215. Repairing carry attains it.
        assert (volume.total(), sum(d // 50 for d in volume.values())) == (11807, 215)
        rates, repairs = [], []
        for s in stores:
            d, x = volume[s], lost[s]
            rate = Fraction(100 * (d - x), d)
            gap = max(0, x - d // 50)
            rates.append(rate)
            repairs.append(gap)
            compare(
                details[rule, s],
                units=d,
                lost=x,
                fill=rate,
                allowance=d // 50,
                missed=int(rate < 98),
                repair=gap,
            )
        failed = sum(r < 98 for r in rates)
        assert (failed, sum(repairs)) == expected[rule]
        loss = lost.total()
        counts = [k for k in range(len(stores) + 1) if outcomes[loss] & (1 << k)]
        assert failed in counts
        compare(
            summaries[rule,],
            target=98,
            n=40,
            units=11807,
            planned=236,
            timed_min=21,
            structural=21,
            prefix_min=23,
            final_peak=1,
            prefix_peak=9,
            bought=sum(extras),
            lost=loss,
            fill=Fraction(100 * (11807 - loss), 11807),
            lower=min(counts),
            upper=max(counts),
            failed=failed,
            touched=sum(v > 0 for v in lost.values()),
            worst=min(rates),
            bottom_mean=sum(sorted(rates)[:4]) / 4,
            reserve=sum(repairs),
            pooled_min=max(0, loss - 215),
        )
    print("March passed for 3,360 ledger entries, 120 store totals and 3 rule summaries.")


def check_plans():
    """Verify feasibility and tight lower bounds without calling either flow solver."""
    data = table("retail/coverage.csv", "date", "store")
    plans = table("results/capacity_plans.csv", "sample", "contract", "date", "store")
    assert len(plans) == 4480
    stores = {s for _, s in data}
    dates = sorted({t for t, _ in data if t.startswith("2026-03")})
    for sample, contract in product(("March", "shock"), ("final", "prefix")):
        demand, loss = Counter(), Counter()
        extras = []
        prefix_floor = 0
        for t in dates:
            prior = demand.total()
            day = {s: int(data[t, s]["all_item_units"]) for s in stores}
            demand.update(day)
            if sample == "shock":
                budget = 236 if t == dates[-1] else 0
            else:
                budget = demand.total() // 50 - prior // 50
                prefix_floor = max(
                    prefix_floor, demand.total() // 50 - sum(d // 50 for d in demand.values())
                )
            rows = {s: plans[sample, contract, t, s] for s in stores}
            daily_loss = {s: int(r["lost"]) for s, r in rows.items()}
            loss.update(daily_loss)
            extra = budget - sum(daily_loss.values())
            extras.append(extra)
            assert extra >= 0
            for s in stores:
                compare(rows[s], units=day[s], day_extra=extra)
                assert 0 <= daily_loss[s] <= day[s]
                if contract == "prefix" or t == dates[-1]:
                    assert demand[s] >= 50 * loss[s]
        # With one final disruption only losses up to that day's sales are possible.
        if sample == "shock":
            usable = sum(min(demand[s] // 50, day[s]) for s in stores)
            assert 236 - usable == sum(extras) == max(extras) == 22
        elif contract == "prefix":
            # No store has 50 units on day 1, so that day's 9 losses must all be rescued.
            assert max(int(data[dates[0], s]["all_item_units"]) for s in stores) < 50
            assert extras[0] == max(extras) == 9 and sum(extras) == prefix_floor == 23
        else:
            assert sum(extras) == 236 - sum(d // 50 for d in demand.values()) == 21
            assert max(extras) == 1
    print("All 4,480 entries in the four capacity plans meet the tight total and peak bounds.")


def check_filings():
    """Rebuild the cost bridge with exact fractions and the share-change identity."""
    panel = table("../src/factory_twin/fixtures/companies.csv", "id", "fiscal_year")
    output = table("results/annual_changes.csv", "company", "fy", "metric")
    assert len(panel) == 18 and len(output) == 20
    for (company, year), new in panel.items():
        old = panel.get((company, str(int(year) - 1)))
        if not old:
            continue
        x, y = Fraction(old["sales_m"]), Fraction(new["sales_m"])
        for metric in ("cost_m", "cost_of_sales_m"):
            if not new[metric]:
                continue
            row = output.pop((company, year, metric))
            assert row["currency"] == new["currency"] == old["currency"]
            a, b = Fraction(old[metric]), Fraction(new[metric])
            difference = (b * x - a * y) / (x * y)
            shift = difference * y
            compare(
                row,
                old_share=100 * a / x,
                new_share=100 * b / y,
                bp=10_000 * difference,
                growth=100 * (y - x) / x,
                cost_growth=100 * (b - a) / a,
                stores_growth=100 * (Fraction(new["stores"]) / int(old["stores"]) - 1),
                cost_change_m=b - a,
                residual_m=shift,
                constant_ratio_change_m=b - a - shift,
            )
    assert not output
    print("All 20 year-over-year cost bridges reconciled against 18 company-year records.")


def check_dispatch():
    """Audit the fictional tea network's adjusted costs and feasible policy ranking."""
    plans = table("results/dispatch.csv", "stores", "capacity_pct", "policy")
    groups = defaultdict(dict)
    for (stores, capacity, policy), row in plans.items():
        n, units, lost = (int(row[k]) for k in ("stores", "units", "lost"))
        assert 0 <= lost < units
        served = units - lost
        fill = Fraction(100 * served, units)
        freight = 135 * int(row["trucks"])
        stops = Fraction(row["stops"])
        assert stops % 14 == 0
        # The two depots each cost $780/day for 21 days. Inventory consumed
        # replaces the cash cost of production in the adjusted comparison.
        adjusted = (
            2 * 780 * 21 + freight + stops + Fraction(row["holding"]) + Fraction(row["consumed"])
        )
        compare(
            row,
            n=n,
            freight=freight,
            adjusted=adjusted,
            unit_cost=adjusted / served,
            fill=fill,
            qualifies=int(fill >= 98),
            failed=int(row["touched"]),
        )
        groups[stores, capacity][policy] = (fill, adjusted / served)
    assert len(groups) == 9 and len(plans) == 54
    for group, costs in groups.items():
        eligible = {policy: cost for policy, (rate, cost) in costs.items() if rate >= 98}
        winner = min(eligible, key=eligible.get, default=None)
        for policy in costs:
            compare(plans[*group, policy], winner=int(policy == winner))
    # At 120 stores, moving from two to three days gives up 54 filled cases.
    # This is an indifference price per extra case ignoring any other penalties.
    two = plans["120", "100", "pool-2"]
    three = plans["120", "100", "pool-3"]
    compare(two, units=27168, lost=0, trucks=120, stops=16800)
    compare(three, units=27168, lost=54, trucks=137, stops=11760, failed=54, below98=0)
    saved = Fraction(two["adjusted"]) - Fraction(three["adjusted"])
    assert saved == Fraction("3120.61")
    print(
        f"54 dispatch options passed. The two-day alternative costs ${float(saved / 54):.2f}"
        " per extra case filled in the 120-store scenario."
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the checks are enabled.")
    check_bounds()
    check_flows()
    check_march()
    check_plans()
    check_filings()
    check_dispatch()
