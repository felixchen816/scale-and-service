"""Regenerate the retail experiments and filing arithmetic with Python 3.12."""

import csv
import itertools
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import median_low

from service import allocate, audit, flow_min, prefix_min, schedule

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(name, table):
    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]), lineterminator="\n")
        writer.writeheader()
        for row in table:
            writer.writerow(
                {k: round(v, 7) if isinstance(v, (float, Decimal)) else v for k, v in row.items()}
            )


def panel(month="03", subset="all"):
    daily = read(ROOT / "retail" / "coverage.csv")
    volume = {(r["date"], r["store"]): int(r["all_item_units"]) for r in daily}
    days = sorted({t for t, _ in volume if t[5:7] == month})
    stores = sorted({i for _, i in volume})
    if subset == "continuous":
        stores = [i for i in stores if all(volume[t, i] for t in days)]
    if subset == "basket":
        volume = defaultdict(int)
        for r in read(ROOT / "retail" / "panel.csv"):
            volume[r["date"], r["store"]] += int(r["units"])
    if subset == "median":
        for i in stores:
            for t in days:
                if not volume[t, i]:
                    volume[t, i] = median_low(
                        [v for (u, j), v in volume.items() if j == i and u[5:7] == "02" and v]
                    )
    return days, stores, [[volume[t, i] for i in stores] for t in days]


def peak(shortages, required):
    """Minimum common daily standby limit if unused units cannot move across days."""
    low, high = 0, max(shortages)
    while low < high:
        trial = (low + high) // 2
        if required([max(v - trial, 0) for v in shortages]) == 0:
            high = trial
        else:
            low = trial + 1
    return low


def experiment(label, days, stores, rows, target=98, shock=False, reverse=False, daily=None):
    totals = [sum(col) for col in zip(*rows)]
    safe = [d * (100 - target) // 100 for d in totals]
    budgets = schedule(rows, target, shock) if daily is None else daily
    minimum = flow_min(rows, budgets, safe)
    prefix_minimum = prefix_min(rows, budgets, target)
    final_peak = peak(budgets, lambda b: flow_min(rows, b, safe))
    prefix_peak = peak(budgets, lambda b: prefix_min(rows, b, target))
    assert prefix_peak >= final_peak
    assert prefix_minimum >= minimum
    stat, detail, ledgers = [], [], []
    for rule in ("daily", "carry", "guard"):
        losses = allocate(rows, budgets, rule, target, reverse)
        actual = [sum(col) for col in zip(*losses)]
        summary = audit(totals, actual, target)
        bought = sum(budgets) - sum(actual)
        assert not bought or rule == "guard"
        if rule == "guard":
            assert bought >= prefix_minimum
        assert rule != "guard" or summary["reserve"] == 0
        assert summary["reserve"] + bought >= minimum >= max(0, sum(budgets) - sum(safe))
        stat.append(
            dict(
                sample=label,
                target=target,
                rule=rule,
                planned=sum(budgets),
                structural=max(0, sum(budgets) - sum(safe)),
                timed_min=minimum,
                prefix_min=prefix_minimum,
                bought=bought,
                final_peak=final_peak,
                prefix_peak=prefix_peak,
                **summary,
            )
        )
        for store, d, x, a in zip(stores, totals, actual, safe):
            detail.append(
                {
                    "sample": label,
                    "rule": rule,
                    "store": store,
                    "units": d,
                    "lost": x,
                    "allowance": a,
                    "missed": int(x > a),
                    "repair": max(0, x - a),
                    "fill": (d - x) * 100 / d if d else "",
                }
            )
        prefix = [0] * len(stores)
        used = [0] * len(stores)
        for day, ds, loss, budget in zip(days, rows, losses, budgets):
            for i, (store, d, x) in enumerate(zip(stores, ds, loss)):
                prefix[i] += d
                used[i] += x
                if rule == "guard":
                    assert 100 * used[i] <= prefix[i] * (100 - target)
                ledgers.append(
                    {
                        "sample": label,
                        "rule": rule,
                        "date": day,
                        "store": store,
                        "units": d,
                        "lost": x,
                        "day_budget": budget,
                        "day_extra": budget - sum(loss),
                        "cumulative_units": prefix[i],
                        "cumulative_lost": used[i],
                    }
                )
    return stat, detail, ledgers


def run():
    data = panel()
    samples = [
        ("March", data, {}),
        ("February", panel("02"), {}),
        ("continuous", panel(subset="continuous"), {}),
        ("median", panel(subset="median"), {}),
        ("basket", panel(subset="basket"), {}),
        ("reverse", data, {"reverse": True}),
        ("shock", data, {"shock": True}),
    ]
    for q in (90, 95, 97, 99):
        samples.append((f"target{q}", data, {"target": q}))
    days, stores, rows = data
    for i in range(4):
        samples.append(
            (f"week{i + 1}", (days[7 * i : 7 * i + 7], stores, rows[7 * i : 7 * i + 7]), {})
        )
        samples.append(
            (
                f"fixed{i + 1}",
                (days[7 * i : 7 * i + 7], stores, rows[7 * i : 7 * i + 7]),
                {"daily": schedule(rows)[7 * i : 7 * i + 7]},
            )
        )
    for k in (2, 5, 10):
        samples.append((f"scale{k}", (days, stores, [[k * v for v in ds] for ds in rows]), {}))
    stats, details, ledgers = [], [], []
    for label, inputs, opts in samples:
        stat, detail, ledger = experiment(label, *inputs, **opts)
        stats.extend(stat)
        details.extend(detail)
        if label == "March":
            ledgers.extend(ledger)
    save("service", stats)
    # Circular date shifts preserve every store total and the allocation of volume across stores.
    offsets = []
    for offset in range(28):
        stat, _, _ = experiment(
            str(offset), days[offset:] + days[:offset], stores, rows[offset:] + rows[:offset]
        )
        offsets.extend(stat)
    save("rotations", offsets)
    witnesses = []
    for label in ("March", "shock"):
        case = next(r for r in stats if r["sample"] == label)
        b = schedule(rows, shock=(label == "shock"))
        for contract in ("final", "prefix"):
            witness = {}
            k = case[contract + "_peak"]
            if contract == "final":
                safe = [sum(col) // 50 for col in zip(*rows)]
                extra = flow_min(rows, b, safe, peak=k, witness=witness)
                assert extra == case["timed_min"]
            else:
                extra = prefix_min(rows, b, peak=k, witness=witness)
                assert extra == case["prefix_min"]
            used = [0] * len(stores)
            units = [0] * len(stores)
            spent = 0
            for t, ds in enumerate(rows):
                start = len(days) + (t * len(stores) if contract == "prefix" else 0)
                loss = [witness.get((t, start + i), 0) for i in range(len(stores))]
                bought = b[t] - sum(loss)
                assert 0 <= bought <= k
                spent += bought
                for i, d in enumerate(ds):
                    x = loss[i]
                    assert 0 <= x <= d
                    used[i] += x
                    units[i] += d
                    if t == len(days) - 1 or contract == "prefix":
                        assert used[i] <= units[i] // 50
                    witnesses.append(
                        {
                            "sample": label,
                            "contract": contract,
                            "date": days[t],
                            "store": stores[i],
                            "units": d,
                            "lost": x,
                            "day_extra": bought,
                        }
                    )
            assert spent == extra
    save("capacity_plans", witnesses)
    save("stores", details)
    save("ledger", ledgers)


def filings():
    companies = defaultdict(list)
    for r in read(ROOT.parent / "src/factory_twin/fixtures/companies.csv"):
        companies[r["id"]].append(r)
    changes = []
    for company, rows in companies.items():
        rows.sort(key=lambda r: r["period_end"])
        assert len(rows) == 3
        for line in ("cost_m", "cost_of_sales_m"):
            if not rows[0][line]:
                continue
            for old, new in itertools.pairwise(rows):
                x, y = Decimal(old["sales_m"]), Decimal(new["sales_m"])
                a, b = Decimal(old[line]), Decimal(new[line])
                volume = (y - x) * a / x
                residual = b - y * a / x
                assert abs(volume + residual - (b - a)) < Decimal("1e-12")
                changes.append(
                    {
                        "company": company,
                        "fy": new["fiscal_year"],
                        "metric": line,
                        "currency": new["currency"],
                        "old_share": 100 * a / x,
                        "new_share": 100 * b / y,
                        "bp": 10000 * (b / y - a / x),
                        "growth": 100 * (y / x - 1),
                        "cost_growth": 100 * (b / a - 1),
                        "stores_growth": 100
                        * (Decimal(new["stores"]) / Decimal(old["stores"]) - 1),
                        "cost_change_m": b - a,
                        "constant_ratio_change_m": volume,
                        "residual_m": residual,
                    }
                )
    save("annual_changes", changes)


if __name__ == "__main__":
    run()
    filings()
