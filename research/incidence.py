"""Accounting incidence for the M5 replay. Run with Python 3.12 from the repository root.

    python research/incidence.py "$data_dir/panel.csv"
    python research/incidence.py "$data_dir/panel.csv" --check

Use research/m5/extract.py for the fingerprinted local input. No external packages.
Omit --check to regenerate all incidence*.csv. The primary panel covers blocks 1–68.
A bill is h times an indicator for a failed store-department contract plus g times
units exceeding its allowance in that block. It is a hypothetical charge to the
responsible budget. The bills do not identify lost margins or measure surplus.
No rationality, transfers, sampling or data-generating process are assumed.

Every change is carry minus daily, with no change in available processing slots.
At larger accounting units, sum the *same* bills before taking signs. Neither the
dispatch nor the service guarantee is pooled. Gross increases and decreases are
positive numbers. Net change is gross increases minus gross decreases. The first
and second halves are blocks 1–34 and 35–68, with no fitted parameters.

incidence.csv reports signs by level of accounting, net and gross changes,
extremes and counts for the fee and for shorted units. h=5, g=1 is illustrative.
The reverse and spare10 rows change tie order and supply schedule respectively.
Exact and spare10_exact accumulate the actual daily pro-rata shortage shares in
carry priority at 2% and 1.9% planned shortage. The service clause stays at 98%.
The latter is an additional exploratory control. Only its daily rule is present
in the original panel of results. m5_report.py independently tests the exact-share
algorithm against a direct fractional implementation.
incidence_persistence.csv tabulates first-half vs second-half signs of summed
changes for 70 recurring store-department accounts, including all zero cells.
incidence_size.csv ranks stores by *previous* block units within department,
breaking exact ties by ascending store code. Blocks 2–68 each contribute five
accounts per department to each half of the ranking, even when preferring high
codes in dispatch ties. Losses are unserved units regardless of the guarantee.
incidence_omit.csv excludes one store from fee accounting after allocation, leaving
eligibility, original dispatches and bills to all other accounts fixed.
"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from m5.extract import DATES, DEPTS, STORES
from replicate import TESTS, exact_share, load_panel, planned
from service import allocate
from study import RESULTS, read, save

CASES = ("base", "reverse", "spare10", "exact", "spare10_exact")
FEES = ((0, 1), (1, 1), (5, 1), (20, 1), (1, 0))
LEVELS = {
    "account_period": ("store", "dept", "block"),
    "department_period": ("dept", "block"),
    "store_period": ("store", "block"),
    "chain_period": ("block",),
    "account": ("store", "dept"),
    "department": ("dept",),
    "store": ("store",),
    "chain": (),
}


@dataclass(frozen=True)
class Record:
    store: str
    dept: str
    block: int
    rank: int
    volume: int
    daily: int
    carry: int

    def excess(self, losses):
        return max(0, losses - self.volume // 50)

    def changes(self, h, g):
        d, c = self.excess(self.daily), self.excess(self.carry)
        return h * ((c > 0) - (d > 0)) + g * (c - d), self.carry - self.daily


def ledger(series, case):
    reference_case = "spare10" if case == "spare10_exact" else case
    references = {
        (int(r["block"]), r["dept"]): r
        for r in read(RESULTS / "m5.csv")
        if r["scenario"] == reference_case and r["scope"] == "department" and int(r["block"]) <= 68
    }
    assert len(references) == 476
    panel = []
    for dept in DEPTS:
        prior = None
        for block in range(1, 69):
            start = 9 + (block - 1) * 28
            series_slice = series[dept][start : start + 28]
            quantities = list(map(sum, zip(*series_slice)))
            ranks = [0] * len(STORES)
            if prior is not None:
                for rank, i in enumerate(sorted(range(len(STORES)), key=prior.__getitem__), 1):
                    ranks[i] = rank
            prior = quantities
            shortage = planned(series_slice, TESTS[reference_case])
            ref = references.pop((block, dept))
            assert (ref["start"], ref["end"]) == (DATES[start], DATES[start + 27])
            assert len(quantities) == int(ref["n"]) == 10 and min(quantities) > 0
            assert sum(quantities) == int(ref["units"])
            assert sum(shortage) == int(ref["planned"])
            losses = {}
            for rule in ("daily", "carry"):
                if rule == "carry" and case in {"exact", "spare10_exact"}:
                    dispatch = exact_share(series_slice, shortage)
                else:
                    dispatch = allocate(series_slice, shortage, rule, reverse=(case == "reverse"))
                assert [sum(day) for day in dispatch] == shortage
                assert all(
                    0 <= x <= d
                    for day, amounts in zip(dispatch, series_slice, strict=True)
                    for x, d in zip(day, amounts, strict=True)
                )
                losses[rule] = list(map(sum, zip(*dispatch)))
                gaps = [max(0, x - d // 50) for x, d in zip(losses[rule], quantities, strict=True)]
                if case == reference_case or rule == "daily":
                    assert sum(gaps) == int(ref[rule + "_repair"])
                    assert sum(x > 0 for x in gaps) == int(ref[rule + "_failed"])
            for i, store in enumerate(STORES):
                panel.append(
                    Record(
                        store,
                        dept,
                        block,
                        ranks[i],
                        quantities[i],
                        losses["daily"][i],
                        losses["carry"][i],
                    )
                )
    assert len(panel) == 4760 and not references
    return panel


def totals(panel, keys, h, g):
    """Sum fee changes and changes in physical units lost under the same grouping."""
    sums = defaultdict(lambda: [0, 0])
    for r in panel:
        group = tuple(getattr(r, field) for field in keys)
        bill, lost = r.changes(h, g)
        sums[group][0] += bill
        sums[group][1] += lost
    return sums


def signs(values):
    up = sum(max(v, 0) for v in values)
    down = sum(max(-v, 0) for v in values)
    assert sum(values) == up - down
    return {
        "lower": sum(v < 0 for v in values),
        "tied": values.count(0),
        "higher": sum(v > 0 for v in values),
        "gross_decrease": down,
        "gross_increase": up,
        "net": sum(values),
        "min": min(values),
        "max": max(values),
    }


def aggregate(panel, keys, h, g):
    groups = totals(panel, keys, h, g)
    fee, units = map(list, zip(*groups.values()))
    return {
        "groups": len(groups),
        **{f"fee_{key}": v for key, v in signs(fee).items()},
        **{f"lost_{key}": v for key, v in signs(units).items()},
        "more_lost_same_fee": sum(x > 0 and b == 0 for b, x in groups.values()),
        "fewer_lost_same_fee": sum(x < 0 and b == 0 for b, x in groups.values()),
    }


def persistence(panel, h, g):
    def sign(v):
        return "higher" if v > 0 else "lower" if v < 0 else "tied"

    key = LEVELS["account"]
    early = totals([r for r in panel if r.block <= 34], key, h, g)
    late = totals([r for r in panel if r.block > 34], key, h, g)
    assert early.keys() == late.keys() and len(early) == 70
    for i, outcome in enumerate(("fee", "lost")):
        changes = Counter((sign(early[k][i]), sign(late[k][i])) for k in early)
        for a, b in product(("lower", "tied", "higher"), repeat=2):
            yield {"outcome": outcome, "early": a, "late": b, "accounts": changes[a, b]}


def size_groups(panel):
    net = 0
    for name, ranks in (("lower", range(1, 6)), ("upper", range(6, 11))):
        part = [r for r in panel if r.rank in ranks]
        assert len(part) == 5 * 7 * 67
        out = aggregate(part, LEVELS["account_period"], 5, 1)
        net += out["lost_net"]
        yield {
            "lagged_sales_half": name,
            "units": sum(r.volume for r in part),
            "daily_lost": sum(r.daily for r in part),
            "carry_lost": sum(r.carry for r in part),
            **out,
        }
    assert net == 0


def tables(series):
    results = {
        name: []
        for name in ("incidence", "incidence_persistence", "incidence_omit", "incidence_size")
    }
    for case in CASES:
        panel = ledger(series, case)
        for h, g in FEES:
            meta = {"scenario": case, "h": h, "g": g}
            pooled = totals(panel, (), h, g)[()]
            by_level = {}
            for level, keys in LEVELS.items():
                out = aggregate(panel, keys, h, g)
                assert [out["fee_net"], out["lost_net"]] == pooled and pooled[1] == 0
                by_level[level] = out
                results["incidence"].append({**meta, "level": level, **out})
            # Adding bills before taking positive parts cannot raise gross increases.
            for coarse, fine in product(LEVELS, repeat=2):
                if set(LEVELS[coarse]) < set(LEVELS[fine]):
                    for measure in ("fee_gross_increase", "lost_gross_increase"):
                        assert by_level[coarse][measure] <= by_level[fine][measure]
            for row in persistence(panel, h, g):
                results["incidence_persistence"].append({**meta, **row})
            stores = totals(panel, LEVELS["store"], h, g)
            for (store,), (bill, units) in stores.items():
                results["incidence_omit"].append(
                    {
                        **meta,
                        "omitted": store,
                        "omitted_fee_change": bill,
                        "remaining_fee_change": pooled[0] - bill,
                        "omitted_lost_change": units,
                    }
                )
        for row in size_groups(panel):
            results["incidence_size"].append({"scenario": case, "h": 5, "g": 1, **row})
    return results


def test():
    # A two-unit reallocation changes both accounts' service and reduces total fees.
    panel = [Record("A", "X", 1, 0, 100, 0, 2), Record("B", "X", 1, 0, 100, 5, 3)]
    result = aggregate(panel, LEVELS["account_period"], 5, 1)
    assert result["fee_net"] == -2 and result["more_lost_same_fee"] == 1
    assert result["lost_gross_decrease"] == result["lost_gross_increase"] == 2
    # Moving one additional unit crosses A's allowance and triggers a new fixed fee.
    panel = [Record("A", "X", 1, 0, 100, 2, 3), Record("B", "X", 1, 0, 100, 5, 4)]
    result = aggregate(panel, LEVELS["account_period"], 5, 1)
    assert result["fee_gross_increase"] == 6 and result["fee_gross_decrease"] == 1
    assert aggregate(panel, (), 5, 1)["fee_net"] == 5
    assert aggregate(panel, (), 0, 1)["fee_net"] == 0


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("panel", type=Path)
    parser.add_argument("--check", action="store_true", help="Verify all CSVs without writing")
    args = parser.parse_args()
    test()
    output = tables(load_panel(args.panel))
    for name, rows in output.items():
        if args.check:
            expected = [{k: str(v) for k, v in row.items()} for row in rows]
            assert read(RESULTS / (name + ".csv")) == expected, name
        else:
            save(name, rows)
        print(name, len(rows), "rows")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the checks are enabled.")
    main()
