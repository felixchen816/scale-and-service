"""Reproduce the economics working paper. Run with Python 3.12 from a clean copy.

Without arguments, use the public shipment ledger and included retail summary
files. Supply the verified panel for a complete item-sales replication.
"""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from study import RESULTS, ROOT, read


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def values(file, columns, **where):
    rows = read(RESULTS / (file + ".csv"))
    return [
        tuple(float(r[k]) for k in columns.split())
        for r in rows
        if all(r[k] == str(v) for k, v in where.items())
    ]


def audit():
    # Fixed-run regressions keyed to tables and coefficients in the paper.
    assert len(values("annual_changes", "bp", metric="cost_m")) == 12
    company = values("annual_changes", "bp", metric="cost_m")[1::2]
    assert [round(x[0], 2) for x in company] == [-15.43, -243.53, 40.42, -50.17, -7.65, 3.88]
    assert values(
        "econ_ship", "separate pooled reduction offset rounding", sample="all", grace=0
    ) == [
        (166, 14, 152, 144, 8),
        (269, 98, 171, 140, 31),
        (402, 277, 125, 81, 44),
        (591, 499, 92, 43, 49),
        (737, 665, 72, 5, 67),
        (786, 733, 53, 0, 53),
        (798, 798, 0, 0, 0),
    ]
    assert values("econ_ship_ref", "p025 p975") == [
        (69, 96),
        (90, 116),
        (65, 84),
        (61, 73),
        (68, 72),
        (53, 54),
        (0, 0),
    ]
    assert values(
        "scale_econ", "partitions sum_over_partitions min_fixed max_fixed", shortage_bp=200
    ) == [(1, 0, 0, 0), (126, 28757, 204, 253), (945, 876855, 896, 963), (1, 2104, 2104, 2104)]
    assert values("scale_econ_granularity", "reserve_slots", shortage_bp=200) == [
        (2104,),
        (904,),
        (197.6,),
        (38.1,),
        (2.64,),
        (0,),
    ]
    for name, pool, separate in (
        ("fixed7", 682, 9140),
        ("fixed14", 217, 4458),
        ("main", 0, 2104),
        ("fixed56", 0, 919),
        ("weekly", 0, 2104),
        ("late", 0, 2812),
        ("delta-1", 0, 293),
        ("delta-10", 0, 3),
        ("delta10", 65440, 67544),
        ("last", 0, 30),
        ("march", 0, 21),
    ):
        assert values("econ_design", "pooled separate", design=name) == [(pool, separate)]
    assert values("econ_states", "e n one optimal") == [
        (2, 9, 1, 1),
        (3, 76, 1, 1),
        (4, 159, 0, 2),
        (5, 176, -2, 2),
        (6, 50, -5, 3),
        (7, 6, -9, 3),
    ]
    assert values("econ_cost", "full state uniform sorting concentration", b=2, u="2.0") == [
        (923, 85, 0, 85, 838)
    ]
    assert values(
        "m5_summary",
        "daily_failed daily_repair carry_failed carry_repair reversal",
        sample="main",
        scope="department",
        dept="ALL",
        scenario="base",
    ) == [(2298, 4727, 2104, 2104, 113)]

    def incidence(level):
        return values(
            "incidence",
            "fee_lower fee_tied fee_higher fee_gross_decrease fee_gross_increase",
            scenario="base",
            h=5,
            g=1,
            level=level,
        )[0]

    assert incidence("account_period") == (1839, 1959, 962, 9365, 5772)
    assert incidence("department_period") == (387, 13, 76, 3866, 273)
    assert incidence("account") == (57, 1, 12, 4032, 439)
    assert incidence("chain_period") == (68, 0, 0, 3593, 0)
    for scenario, gross, net, adverse in (
        ("base", 3585, 575, 962),
        ("exact", 3575, 592, 952),
        ("spare10", 10285, -7551, 0),
        ("spare10_exact", 3692, 598, 19),
    ):
        assert values(
            "incidence",
            "lost_gross_increase fee_higher",
            h=5,
            g=1,
            scenario=scenario,
            level="account_period",
        ) == [(gross, adverse)]
        assert values(
            "incidence_size", "lost_net", lagged_sales_half="lower", scenario=scenario
        ) == [(net,)]
    assert values("econ_ship", "late reduction", sample="all", grace=7, target=90) == [(508, 133)]
    assert values("original_checks", "daily_failed daily_repair carry_failed carry_repair")[:3] == [
        (14, 75, 21, 21),
        (14, 70, 9, 9),
        (10, 41, 0, 0),
    ]
    assert len(values("econ_cost", "b u")) == 65
    for pct, days, amt in ((100, 2, 408420.86), (100, 3, 405300.25), (110, 3, 404602.11)):
        assert values(
            "dispatch", "adjusted", stores=120, capacity_pct=pct, policy=f"pool-{days}"
        ) == [(amt,)]
    print("Fixed-run table checks passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", nargs="?", type=Path, help="Verified daily M5 panel")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to enable verification.")
    source = [*RESULTS.glob("*.csv"), *(ROOT / "economics").glob("*.dat")]
    previous = {f: digest(f) for f in source}
    panel = [str(args.panel.resolve())] if args.panel else []

    def run(file, *extra):
        print("Running", file, flush=True)
        subprocess.run([sys.executable, str(ROOT / file), *extra], cwd=ROOT.parent, check=True)

    run("settlement.py")
    run("retail/extract.py", "--check")
    if panel:
        run("replicate.py", *panel)
        run("m5/verify.py", *panel)
        run("incidence.py", *panel)
        run("scale_economics.py", *panel)
    run("m5_report.py")
    run("economics_test.py", *panel)
    audit()
    diff = [str(f.relative_to(ROOT)) for f, v in previous.items() if digest(f) != v]
    if diff:
        raise SystemExit(f"Results changed relative to the starting copy. Inspect {diff}")
    print(
        "All regenerated files match the starting copy.",
        "Full M5 panel used." if panel else "M5 starting point: bundled aggregate results.",
    )


if __name__ == "__main__":
    main()
