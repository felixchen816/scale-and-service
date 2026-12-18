"""Regenerate the M5 exhibits and penalty analysis from paired aggregate output."""

from collections import Counter
from fractions import Fraction
from random import Random
from statistics import median

from m5.extract import DEPTS
from replicate import TESTS, comparisons, exact_share, planned, summary
from study import RESULTS, ROOT, read, save


def check_rational():
    """Compare cumulative integer priorities against a direct fractional implementation."""
    for days, expected in (([[49, 0], [0, 1]], 14), ([[0, 1], [49, 0]], 1)):
        rows = days * 14
        assert planned(rows, 200) == [0, 1] * 14
        case = summary(rows, planned(rows, 200), "base")
        assert case["end_total"] == case["prefix_total"] == expected
    gen = Random(53)
    for _ in range(120):
        n = gen.randrange(2, 8)
        series = [[gen.randrange(0, 9) for _ in range(n)] for _ in range(14)]
        series[gen.randrange(14)] = [0] * n
        losses = [gen.randrange(sum(ds) + 1) for ds in series]
        entitlement = [Fraction(0)] * n
        previous = [0] * n
        observed = exact_share(series, losses)
        for ds, b, record in zip(series, losses, observed):
            available = list(ds)
            if sum(ds):
                entitlement = [s + Fraction(b * d, sum(ds)) for s, d in zip(entitlement, ds)]
            for _ in range(b):
                candidates = [(entitlement[i] - previous[i], i) for i in range(n) if available[i]]
                idx = max(candidates)[1]
                previous[idx] += 1
                available[idx] -= 1
            assert record == [d - a for d, a in zip(ds, available)]


def read_results():
    rows = read(RESULTS / "m5.csv")
    assert len(rows) == 69 * (7 * len(TESTS) + 2)
    index = {}
    for entry in rows:
        x = {k: int(v) if v.isdigit() else v for k, v in entry.items()}
        key = (x["block"], x["scope"], x["dept"], x["scenario"])
        assert key not in index
        index[key] = x
        if x["scope"] != "matched":
            assert x["planned"] == x["units"] * TESTS[x["scenario"]] // 10000
        assert x["empty_cells"] <= 280 and x["n"] <= 10
        for rule in ("daily", "carry"):
            r, h = x[rule + "_repair"], x[rule + "_failed"]
            assert 0 <= h <= x["n"] and h <= r <= x["planned"]
            assert r - h == x[rule + "_deep"]
            assert r == x["planned"] - x["allowance"] + x[rule + "_unused"]
        if x["scenario"] == "base":
            assert x["guard_peak"] >= x["prefix_peak"] >= x["end_peak"]
            assert x["guard_total"] >= x["prefix_total"] >= x["end_total"]
    for block in range(1, 70):
        parts = []
        for d in DEPTS:
            ref = index[block, "department", d, "base"]
            parts.append(ref)
            for test in TESTS:
                x = index[block, "department", d, test]
                assert all(x[k] == ref[k] for k in ("start", "end", "units", "n", "allowance"))
                if test == "exact":
                    assert all(
                        x[k] == ref[k] for k in ("daily_failed", "daily_repair", "daily_worst")
                    )
        matched = index[block, "matched", "ALL", "base"]
        pooled = index[block, "pooled", "ALL", "base"]
        assert sum(r["units"] for r in parts) == pooled["units"] == matched["units"]
        assert sum(r["planned"] for r in parts) == matched["planned"]
        assert 0 <= pooled["planned"] - matched["planned"] <= 6
        for measure in ("end_total", "prefix_total"):
            assert matched[measure] <= sum(r[measure] for r in parts)
    return index


def check_exhibits(rows):
    """Check section 8 against the fixed panel, including exploratory comparisons."""
    main = [
        r
        for (j, scope, _, scenario), r in rows.items()
        if j <= 68 and scope == "department" and scenario == "base"
    ]
    assert len(main) == 476
    # Compare every saved summary cell with its constituent records.
    summary_rows = read(RESULTS / "m5_summary.csv")
    rebuilt = list(comparisons(list(rows.values())))
    for given, calculated in zip(summary_rows, rebuilt, strict=True):
        assert given == {
            k: str(round(v, 7) if isinstance(v, float) else v) for k, v in calculated.items()
        }
    for case, expected in {
        "base": (2298, 4727, 2104, 2104, 113),
        "spare10": (326, 974, 3, 3, 0),
        "spare50": (88, 239, 0, 0, 0),
        "reverse": (2287, 4759, 2104, 2104, 116),
        "exact": (2298, 4727, 2104, 2104, 113),
    }.items():
        row = next(
            r
            for r in rebuilt
            if r["sample"] == "main"
            and r["scenario"] == case
            and r["scope"] == "department"
            and r["dept"] == "ALL"
        )
        assert (
            tuple(
                row[k]
                for k in (
                    "daily_failed",
                    "daily_repair",
                    "carry_failed",
                    "carry_repair",
                    "reversal",
                )
            )
            == expected
        )
    weaker = [
        r
        for (j, _, _, case), r in rows.items()
        if j <= 68 and case == "spare10" and float(r["carry_worst"]) < float(r["daily_worst"])
    ]
    assert len(weaker) == 260 and all(r["daily_failed"] == r["carry_failed"] == 0 for r in weaker)
    others = [r for r in main if r["dept"] != "HOBBIES_2"]
    assert len(others) == 408
    assert sum(r["daily_failed"] - r["carry_failed"] for r in others) == 171
    assert sum(r["daily_repair"] - r["carry_repair"] for r in others) == 1749
    assert (
        sum(
            r["daily_failed"] < r["carry_failed"] and r["daily_repair"] > r["carry_repair"]
            for r in others
        )
        == 96
    )
    together = [rows[j, "matched", "ALL", "base"] for j in range(1, 69)]
    assert all(r["guard_total"] == r["prefix_total"] for r in together)
    assert sum(r["guard_peak"] == r["prefix_peak"] for r in together) == 47
    assert sum(r["guard_peak"] - r["prefix_peak"] for r in together) * 100 == 2100
    print("Verified the summary, all five comparisons and the follow-up checks in Section 8.")


def report(rows):
    by_period = []
    prices = []
    fee = []
    for sample, periods in (("main", range(1, 69)), ("last", [69])):
        for case in TESTS:
            records = [rows[j, "department", d, case] for j in periods for d in DEPTS]
            all_h = sum(x["carry_failed"] - x["daily_failed"] for x in records)
            all_r = sum(x["daily_repair"] - x["carry_repair"] for x in records)
            print(sample, case, "change in failures", all_h, "avoided excess units", all_r)
            for j in periods:
                subset = [r for r in records if r["block"] == j]
                diff_h = sum(x["carry_failed"] - x["daily_failed"] for x in subset)
                saved = sum(x["daily_repair"] - x["carry_repair"] for x in subset)
                rev = sum(
                    x["carry_failed"] > x["daily_failed"] and x["carry_repair"] < x["daily_repair"]
                    for x in subset
                )
                by_period.append(
                    {
                        "sample": sample,
                        "scenario": case,
                        "block": j,
                        "start": subset[0]["start"],
                        "delta_failed": diff_h,
                        "saved": saved,
                        "reversal": rev,
                    }
                )
            # Ratio h/g. h is the fee per failing contract and g the fee per excess unit.
            for rate in range(31):
                cash = [
                    rate * (x["carry_failed"] - x["daily_failed"])
                    + x["carry_repair"]
                    - x["daily_repair"]
                    for x in records
                ]
                daily = sum(rate * x["daily_failed"] + x["daily_repair"] for x in records)
                carry = sum(rate * x["carry_failed"] + x["carry_repair"] for x in records)
                assert carry - daily == sum(cash) == all_h * rate - all_r
                fee.append(
                    {
                        "sample": sample,
                        "scenario": case,
                        "ratio": rate,
                        "daily": daily,
                        "carry": carry,
                        "difference": carry - daily,
                        "carry_cheaper": sum(v < 0 for v in cash),
                        "ties": cash.count(0),
                        "daily_cheaper": sum(v > 0 for v in cash),
                    }
                )
        for rate in range(31):
            options = {
                r["scenario"]: r for r in fee if r["sample"] == sample and r["ratio"] == rate
            }
            for option in ("spare10", "spare50"):
                bought = sum(
                    rows[j, "department", d, "base"]["planned"]
                    - rows[j, "department", d, option]["planned"]
                    for j in periods
                    for d in DEPTS
                )
                low, high = options["base"], options[option]
                savings = min(low["daily"], low["carry"]) - min(high["daily"], high["carry"])
                prices.append(
                    {
                        "sample": sample,
                        "scenario": option,
                        "ratio": rate,
                        "added_units": bought,
                        "avoided_fee_in_g": savings,
                        "break_even_cost_in_g": savings / bought,
                    }
                )
    baseline = next(
        r for r in fee if r["sample"] == "main" and r["scenario"] == "base" and r["ratio"] == 5
    )
    assert (
        baseline["carry_cheaper"],
        baseline["daily_cheaper"],
        baseline["ties"],
        baseline["difference"],
    ) == (387, 76, 13, -3593)
    example = next(
        r
        for r in prices
        if r["sample"] == "main" and r["scenario"] == "spare10" and r["ratio"] == 5
    )
    assert (example["added_units"], example["avoided_fee_in_g"]) == (65435, 12606)
    save("m5_penalties", fee)
    save("m5_prices", prices)
    save("m5_periods", by_period)
    core = [x for x in by_period if x["sample"] == "main" and x["scenario"] == "base"]
    with (ROOT / "paper" / "replay.dat").open("w") as f:
        print("block change saved reversal", file=f)
        for x in core:
            print(x["block"], x["delta_failed"], x["saved"], x["reversal"], file=f)
    with (ROOT / "paper" / "penalty.dat").open("w") as f:
        print("ratio boundary spare10 spare50", file=f)
        for rate in range(31):
            diff = {
                r["scenario"]: r["difference"]
                for r in fee
                if r["sample"] == "main" and r["ratio"] == rate
            }
            print(rate, diff["base"], diff["spare10"], diff["spare50"], file=f)
    print("Paired changes per window", Counter(x["delta_failed"] for x in core))
    print("Periods by number of strict reversals", Counter(x["reversal"] for x in core))
    print(
        "Periods by sign of saved excess",
        Counter((x["saved"] > 0) - (x["saved"] < 0) for x in core),
    )
    primary = [
        r
        for (j, scope, _, case), r in rows.items()
        if j <= 68 and scope == "department" and case == "base"
    ]
    for key in ("end_total", "prefix_total", "end_peak", "prefix_peak", "guard_peak"):
        v = [x[key] for x in primary]
        print(key, "min median max", min(v), median(v), max(v))
    for a, b in (("prefix_peak", "end_peak"), ("prefix_total", "end_total")):
        print(a, "greater than", b, sum(r[a] > r[b] for r in primary))


if __name__ == "__main__":
    check_rational()
    rows = read_results()
    check_exhibits(rows)
    report(rows)
