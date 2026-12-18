"""Write the two small data tables used by pgfplots in the Overleaf source."""

from itertools import accumulate

from service import schedule
from study import RESULTS, ROOT, panel, read

PAPER = ROOT / "paper"


def build():
    stores = read(RESULTS / "stores.csv")
    dat = {(r["rule"], r["store"]): r for r in stores if r["sample"] == "March"}
    days, ids, rows = panel()
    with (PAPER / "outlets.dat").open("w") as f:
        print("units daily carry", file=f)
        for store in sorted(ids, key=lambda x: int(dat["daily", x]["units"])):
            daily = dat["daily", store]
            print(daily["units"], daily["fill"], dat["carry", store]["fill"], file=f)
    with (PAPER / "prefix.dat").open("w") as f:
        print("day gap minimum", file=f)
        peak = 0
        for t, loss in enumerate(accumulate(schedule(rows)), 1):
            gap = loss - sum(sum(col) // 50 for col in zip(*rows[:t]))
            peak = max(peak, gap)
            print(t, gap, peak, file=f)
    assert len(days) == 28 and len(ids) == 40


if __name__ == "__main__":
    build()
