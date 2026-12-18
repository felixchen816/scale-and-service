"""Run the Scale & Service model. The prices and demand here are fictional."""

import sys
from collections import Counter
from pathlib import Path

from service import audit
from study import save

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from factory_twin.networks import network_example
from factory_twin.scale import evaluate


def run():
    output = []
    for stores in (60, 100, 120, 140, 160, 180):
        for capacity in [100, 105, 110, 125] if stores == 120 else [100]:
            data = network_example("tea", stores)
            for row in data["supply"]:
                row["capacity"] = row["capacity"] * capacity // 100
            for plan in ("dedicated", "daily", "pool-2", "pool-3", "pool-4", "pool-7"):
                result = evaluate(data, plan)
                detail = next(p for p in result["plans"] if p["id"] == plan)
                dem, loss = Counter(), Counter()
                for r in result["stores"]:
                    dem[r["outlet"]] += r["demand"]
                    loss[r["outlet"]] += r["lost"]
                stats = audit(list(dem.values()), [loss[o] for o in dem], 100)
                assert stats["lost"] == detail["lost"] and stats["units"] == detail["demand"]
                assert stats["failed"] == detail["affected_outlets"]
                output.append(
                    dict(
                        stores=stores,
                        capacity_pct=capacity,
                        policy=plan,
                        winner=int(plan == result["best_id"] and result["feasible"]),
                        qualifies=int(detail["eligible"]),
                        trucks=detail["trucks"],
                        adjusted=detail["adjusted_total_cents"] / 100,
                        unit_cost=detail["cost_per_case_cents"] / 100,
                        spend=detail["total_cents"] / 100,
                        freight=detail["truck_cents"] / 100,
                        stops=detail["drop_cents"] / 100,
                        holding=detail["holding_cents"] / 100,
                        consumed=detail["consumed_cents"] / 100,
                        **stats,
                        below98=audit(list(dem.values()), [loss[o] for o in dem], 98)["failed"],
                    )
                )
    save("dispatch", output)


if __name__ == "__main__":
    run()
