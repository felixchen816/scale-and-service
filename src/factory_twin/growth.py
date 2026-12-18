"""Incremental economics of more supply for the same store network and demand."""

from copy import deepcopy

from .operations import BadData, amount, tabular
from .scale import evaluate


def _best(data):
    result = evaluate(data)
    return next(row for row in result["plans"] if row["id"] == result["best_id"])


def expansion(data: dict, added_pct, daily_cost) -> dict:
    """Compare reoptimized networks. Charge the daily increment once per depot."""
    try:
        percent = amount(str(added_pct), minimum=1, maximum=300)
    except ValueError:
        raise BadData("added_pct must be a whole percentage from 1 to 300.") from None
    try:
        daily = amount(str(daily_cost), scale=100, maximum=100_000_000)
    except ValueError:
        raise BadData(
            "daily_cost must be 0 to 1,000,000 currency units per DC with no fractional cents."
        ) from None

    before = _best(data)
    expanded = deepcopy(data)
    added = 0
    for i, row in enumerate(tabular("supply", data["supply"])):
        capacity = amount(row["capacity"])
        increase = capacity * percent // 100
        if capacity + increase > 10_000_000:
            raise BadData(
                f"supply row {i + 2} · expanded capacity exceeds 10,000,000 cases per day."
            )
        expanded["supply"][i]["capacity"] = capacity + increase
        added += increase
    for i, row in enumerate(tabular("depots", data["depots"])):
        cents = amount(row["daily_cost"], scale=100) + daily
        if cents > 1_000_000_000:
            raise BadData(f"depots row {i + 2} · expanded daily_cost exceeds 10,000,000.")
        expanded["depots"][i]["daily_cost"] = f"{cents // 100}.{cents % 100:02d}"

    after = _best(expanded)
    if before["demand"] != after["demand"]:
        raise RuntimeError("capacity comparison changed demand")
    gain = after["filled"] - before["filled"]
    delta = after["adjusted_total_cents"] - before["adjusted_total_cents"]
    return {
        "before": before,
        "after": after,
        "incremental_filled": gain,
        "incremental_cost_cents": delta,
        "break_even_cents": max(0, (delta + gain - 1) // gain) if gain > 0 else None,
        "added_pct": percent,
        "daily_cost_cents_per_dc": daily,
        "days": amount(str(data["days"])),
        "depots": len(data["depots"]),
        "added_capacity": added,
        "data": expanded,
    }
