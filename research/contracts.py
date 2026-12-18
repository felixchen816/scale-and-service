"""Keep requests fixed and change only how many service accounts are protected."""

from fractions import Fraction
from itertools import combinations

from service import allocate, prefix_min, schedule
from study import RESULTS, experiment, panel, read, save


def run():
    days, ids, march = panel()
    _, feb_ids, feb = panel("02")
    assert ids == feb_ids and len(ids) == 40
    demand = list(map(sum, zip(*march)))
    rank = list(map(sum, zip(*feb)))
    orders = {
        "store_code": list(range(40)),
        "prior_volume": sorted(range(40), key=lambda i: (rank[i], ids[i])),
    }
    groups = []
    for sort, order in orders.items():
        previous = (0, 0, 0, 0)
        for n in (1, 2, 4, 5, 8, 10, 20, 40):
            group_size = len(ids) // n
            members = [order[start : start + group_size] for start in range(0, 40, group_size)]
            matrix = [[sum(row[i] for i in block) for block in members] for row in march]
            assert schedule(matrix) == schedule(march)
            result = experiment(sort, days, list(range(n)), matrix)[0][-1]
            metrics = {
                k: result[k]
                for k in ("structural", "timed_min", "final_peak", "prefix_min", "prefix_peak")
            }
            assert sum(map(sum, matrix)) == 11807
            savings = sum(sum(demand[i] % 50 for i in block) // 50 for block in members)
            assert result["structural"] == 21 - savings
            current = tuple(
                result[k] for k in ("timed_min", "final_peak", "prefix_min", "prefix_peak")
            )
            if n in (1, 5, 10, 20, 40):
                assert all(a <= b for a, b in zip(previous, current))
                previous = current
            groups.append(
                {
                    "grouping": sort,
                    "accounts": n,
                    "stores_per_account": group_size,
                    "units": sum(demand),
                    "planned": sum(schedule(matrix)),
                    **metrics,
                    "illustrative_end_bill": 100 * result["final_peak"] + 5 * result["timed_min"],
                    "illustrative_cumulative_bill": 100 * result["prefix_peak"]
                    + 5 * result["prefix_min"],
                }
            )
    save("contracts", groups)
    pairs = []
    for i, j in combinations(range(40), 2):
        a, b = demand[i], demand[j]
        gain = (a + b) // 50 - a // 50 - b // 50
        assert gain == int(a % 50 + b % 50 >= 50)
        pairs.append(
            {
                "store1": ids[i],
                "store2": ids[j],
                "units1": a,
                "units2": b,
                "end_allowance_gain": gain,
            }
        )
    save("pairs", pairs)
    gain = sum(x["end_allowance_gain"] for x in pairs)
    assert len(pairs) == 780 and gain == 431
    print(f"Expected undated reserve for 20 random pairs: {float(21 - Fraction(gain, 39)):.4f}")
    # Recheck the sensitivity statements and online counterexample in the manuscript.
    rotations = read(RESULTS / "rotations.csv")
    assert len(rotations) == 84
    gaps = []
    for row in rotations:
        if row["rule"] == "daily":
            assert 13 <= int(row["failed"]) <= 15 and 74 <= int(row["reserve"]) <= 76
        elif row["rule"] == "carry":
            assert row["failed"] == row["reserve"] == "21"
        else:
            if row["bought"] != row["prefix_min"]:
                gaps.append((int(row["sample"]), int(row["bought"]), int(row["prefix_min"])))
    assert gaps == [(8, 23, 22)]
    rows = [[26, 26, 52], [26, 26, 26], [0, 0, 52], [0, 26, 0]]
    b = schedule(rows)
    assert b == [2, 1, 1, 1] and prefix_min(rows, b) == 1
    assert sum(b) - sum(map(sum, allocate(rows, b, "guard"))) == 2
    print("All grouped schedules, 780 pairs, 28 rotations and the counterexample passed.")


if __name__ == "__main__":
    run()
