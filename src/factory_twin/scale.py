"""Finite supplier capacity, case inventory and truck consolidation by service lane."""

import json
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction

from .operations import CURRENCIES, BadData, amount, tabular

MODEL_VERSION = "scale-1.0"
TABLES = {
    "depots": ("dc",),
    "supply": ("dc", "sku"),
    "lanes": ("lane",),
    "outlets": ("outlet", "sku"),
    "demand": ("outlet", "sku", "date"),
}
MONEY = {"daily_cost", "holding", "unit_cost", "tier_cost", "truck_cost", "drop_cost"}
IDENTIFIERS = {"outlet", "sku", "lane", "dc"}
MAX_WORK = 60_000


def _number(label, value, low, high, scale=1):
    try:
        # Direct Python callers may also provide a number for the threshold.
        return amount(str(value), scale, high, low)
    except ValueError as exc:
        raise BadData(f"{label} · {exc}") from None


def _table(payload, table):
    rows = tabular(table, payload.get(table, []))
    if not rows and table != "demand":
        raise BadData(f"{table} needs at least one row.")
    seen = set()
    for i, row in enumerate(rows, 2):
        prefix = f"{table} row {i}"
        for field, value in row.items():
            label = f"{prefix} · {field}"
            if field in IDENTIFIERS:
                if not value or value.casefold() in {"__proto__", "prototype", "constructor"}:
                    raise BadData(f"{label} needs a nonreserved ID.")
            elif field == "date":
                continue
            elif field in {"tier_cases", "tier_cost"} and not value:
                row[field] = None
            elif field in MONEY:
                row[field] = _number(label, value, 0, 1_000_000_000, 100)
            elif field == "lead_days":
                row[field] = _number(label, value, 0, 14)
            else:
                row[field] = _number(
                    label, value, int(field in {"truck_cases", "tier_cases"}), 10_000_000
                )
        key = tuple(row[k] for k in TABLES[table])
        if key in seen:
            raise BadData(f"{prefix} · duplicate {', '.join(TABLES[table])}.")
        seen.add(key)
        yield prefix, row


def _network(payload):
    allowed = {
        "version",
        "start_date",
        "days",
        "scale_pct",
        "target_pct",
        "cadence_days",
        "currency",
    }
    if not isinstance(payload, dict) or set(payload) - allowed - TABLES.keys():
        raise BadData("Unexpected network fields. Map only the scale tables and settings.")
    if type(payload.get("version", 1)) is not int or payload.get("version", 1) != 1:
        raise BadData("Use scale file version 1.")
    if payload.get("currency") not in CURRENCIES:
        raise BadData("Choose one supported currency for all charges.")
    days = _number("days", payload.get("days"), 1, 90)
    try:
        start = date.fromisoformat(payload["start_date"])
        if start.isoformat() != payload["start_date"] or not 1970 <= start.year <= 2100:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise BadData("start_date needs YYYY-MM-DD in 1970–2100.") from None
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    depots = {row["dc"]: row for _, row in _table(payload, "depots")}
    sources, lanes, stores, assignments = {}, {}, {}, {}
    for prefix, row in _table(payload, "supply"):
        if row["dc"] not in depots:
            raise BadData(f"{prefix} · unknown dc.")
        if (row["tier_cases"] is None) != (row["tier_cost"] is None):
            raise BadData(f"{prefix} · supply both tier_cases and tier_cost or leave both blank.")
        if row["tier_cost"] is not None and row["tier_cost"] > row["unit_cost"]:
            raise BadData(f"{prefix} · tier_cost cannot exceed unit_cost.")
        row["holding"] = depots[row["dc"]]["holding"]
        sources[row["dc"], row["sku"]] = row
    for prefix, row in _table(payload, "lanes"):
        if row["dc"] not in depots:
            raise BadData(f"{prefix} · unknown dc.")
        lanes[row["lane"]] = row
    for prefix, row in _table(payload, "outlets"):
        outlet, lane, sku = row["outlet"], row["lane"], row["sku"]
        if lane not in lanes or assignments.setdefault(outlet, lane) != lane:
            raise BadData(f"{prefix} · assign the outlet to one existing lane.")
        dc = lanes[lane]["dc"]
        if (dc, sku) not in sources:
            raise BadData(f"{prefix} · missing supply for this lane's dc and sku.")
        row.update(dc=dc, lead=lanes[lane]["lead_days"], base=[row["daily_cases"]] * days)
        stores[outlet, sku] = row
    if days * (len(stores) + len(sources)) > MAX_WORK:
        raise BadData("Reduce (outlet/SKU rows + supply rows) × days to 60,000 or less.")

    # A long identifier repeated in every manifest and every shortage can
    # expand a small request into hundreds of MiB. Budget before simulating.
    def code_bytes(*values):
        return sum(len(json.dumps(v, ensure_ascii=False).encode()) - 2 for v in values)

    codes = sum(
        code_bytes(s["dc"], s["lane"], s["outlet"], s["sku"]) * (days + 1)
        + code_bytes(s["outlet"], s["sku"]) * days
        for s in stores.values()
    )
    codes += days * sum(code_bytes(dc, sku) for dc, sku in sources)
    codes += days * sum(code_bytes(lane, lanes[lane]["dc"]) for lane in set(assignments.values()))
    if codes > 8 * 1024 * 1024:
        raise BadData(
            "Repeated ledger identifiers exceed 8 MiB. Shorten codes or narrow the date range."
        )
    index = {day: i for i, day in enumerate(dates)}
    for prefix, row in _table(payload, "demand"):
        key = row["outlet"], row["sku"]
        if key not in stores or row["date"] not in index:
            raise BadData(f"{prefix} · need an existing outlet and SKU and date inside the window.")
        stores[key]["base"][index[row["date"]]] = row["cases"]
    groups = defaultdict(list)
    for key in sorted(stores):
        store = stores[key]
        groups[store["dc"], store["sku"]].append(store)
    return dates, depots, sources, lanes, groups


def _scale(groups, percent):
    # Round cumulative case demand to the nearest whole case, with ties upward.
    for group in groups.values():
        for store in group:
            carry = 50
            demand = []
            for base in store["base"]:
                cases, carry = divmod(base * percent + carry, 100)
                demand.append(cases)
            store["demand"] = demand


def _proportional(claims, available):
    """Integer largest remainders with a stable store-ID tie break."""
    total = sum(claims)
    if available >= total:
        return claims.copy()
    if not available:
        return [0] * len(claims)
    result, remainders = [], []
    for i, claim in enumerate(claims):
        qty, remainder = divmod(available * claim, total)
        result.append(qty)
        remainders.append((-remainder, i))
    for _, i in sorted(remainders)[: available - sum(result)]:
        result[i] += 1
    return result


def _allocate(need, safety, supply):
    immediate = sum(need)
    if supply <= immediate:
        return _proportional(need, supply)
    reserve = _proportional(safety, supply - immediate)
    return [a + b for a, b in zip(need, reserve, strict=True)]


class _Outlet:
    """State for one outlet/SKU. Arrival windows never overlap on a given lane."""

    def __init__(self, row):
        self.row = row
        self.stock = row["on_hand"]
        self.filled = self.received = self.holding = 0
        self.first = None

    def sell(self, begin, end, received, detail):
        row = self.row
        self.received += received
        self.stock += received
        if detail:
            detail["timeline"][begin]["received"] += received
        for day in range(begin, end):
            asked = row["demand"][day]
            sold = min(self.stock, asked)
            self.filled += sold
            self.stock -= sold
            self.holding += self.stock * row["holding"]
            if sold < asked and self.first is None:
                self.first = day
            if detail:
                report = detail["timeline"][day]
                if detail.get("_focus") == (row["outlet"], row["sku"]):
                    arrival = received if day == begin else 0
                    detail["card"].append(
                        {
                            "date": report["date"],
                            "opening": self.stock + sold - arrival,
                            "received": arrival,
                            "demand": asked,
                            "filled": sold,
                            "lost": asked - sold,
                            "closing": self.stock,
                            "holding_cents": self.stock * row["holding"],
                        }
                    )
                report["store_stock"] += self.stock
                report["demand"] += asked
                report["filled"] += sold
                report["lost"] += asked - sold
                if sold < asked:
                    report["affected_outlets"].add(row["outlet"])
                    detail["stockouts"].append(
                        {
                            "date": report["date"],
                            "outlet": row["outlet"],
                            "sku": row["sku"],
                            "demand": asked,
                            "filled": sold,
                            "lost": asked - sold,
                        }
                    )

    def summary(self, dates):
        volume = sum(self.row["demand"])
        return {
            "outlet": self.row["outlet"],
            "lane": self.row["lane"],
            "sku": self.row["sku"],
            "demand": volume,
            "filled": self.filled,
            "lost": volume - self.filled,
            "fill_pct": 100 * self.filled / volume if volume else None,
            "received": self.received,
            "ending_store": self.stock,
            "holding_cents": self.holding,
            "first_stockout": dates[self.first] if self.first is not None else None,
        }


def _warehouse(source, stores, cadence, dates, requests, totals, detail):
    days = len(dates)
    stock, cap = source["on_hand"], source["capacity"]
    # Each lane has constant lead. Sell from opening stock through its initial gap.
    for store in stores:
        lead = store.row["lead"]
        if lead:
            store.sell(0, min(days, lead), 0, detail)

    first = 0
    for ship in range(0, days, cadence):
        demand, reserve = [], []
        for store in stores:
            begin = ship + store.row["lead"]
            if begin >= days:
                demand.append(0)
                reserve.append(0)
                continue
            deficit = sum(store.row["demand"][begin : begin + cadence]) - store.stock
            demand.append(max(deficit, 0))
            reserve.append(max(0, store.row["safety"] + min(0, deficit)))
        target = sum(demand) + sum(reserve)
        made = min(cap * (ship - first + 1), max(0, target - stock))
        released = min(stock + made, target)
        allocations = _allocate(demand, reserve, released)
        if sum(allocations) != released:
            raise RuntimeError("DC release mismatch")
        for store, qty, sales, extra in zip(stores, allocations, demand, reserve, strict=True):
            row = store.row
            arrival = ship + row["lead"]
            if arrival >= days:
                continue
            if sales + extra:
                requests[ship, row["lane"]].append((row["outlet"], row["sku"], sales + extra, qty))
            store.sell(arrival, min(days, arrival + cadence), qty, detail)

        # Build backwards from the dispatch deadline, respecting every day's capacity.
        through = days if ship + cadence >= days else ship + 1
        for day in range(first, through):
            produce = max(0, made - cap * (ship - day)) if day <= ship else 0
            made -= produce
            out = released if day == ship else 0
            opening = stock
            stock += produce - out
            tier = source["tier_cases"] is not None and produce >= source["tier_cases"]
            rate = source["tier_cost"] if tier else source["unit_cost"]
            if stock < 0 or not 0 <= produce <= cap:
                raise RuntimeError("inventory or production bound violated")
            totals["production_cents"] += rate * produce
            totals["made"] += produce
            totals["tier_cases"] += produce if tier else 0
            totals["dc_holding_cents"] += stock * source["holding"]
            totals["shipped"] += out
            if detail:
                report = detail["timeline"][day]
                report["dc_stock"] += stock
                report["made"] += produce
                report["shipped"] += out
                detail["production"].append(
                    {
                        "date": dates[day],
                        "dc": source["dc"],
                        "sku": source["sku"],
                        "capacity": cap,
                        "opening": opening,
                        "made": produce,
                        "unit_cents": rate,
                        "shipped": out,
                        "closing": stock,
                        "tier": tier,
                        "requested": target if day == ship else 0,
                        "shortfall": target - released if day == ship else 0,
                        "production_cents": rate * produce,
                        "holding_cents": stock * source["holding"],
                    }
                )
        first = ship + 1
    totals["ending_dc"] += stock


def _trucks(requests, lanes, dedicated, dates, totals, detail):
    for (day, lane), lines in sorted(requests.items()):
        route = lanes[lane]
        size = route["truck_cases"]
        stops = defaultdict(int)
        for outlet, sku, asked, qty in lines:
            if qty:
                stops[outlet] += qty
        cases = sum(stops.values())
        separate = sum((n + size - 1) // size for n in stops.values())
        trucks = separate if dedicated else (cases + size - 1) // size
        freight = trucks * route["truck_cost"]
        drop = len(stops) * route["drop_cost"]
        totals["truck_cents"] += freight
        totals["drop_cents"] += drop
        totals["trucks"] += trucks
        totals["drops"] += len(stops)
        totals["truck_capacity"] += trucks * size
        totals["trucks_saved"] += separate - trucks
        totals["truck_savings_cents"] += (separate - trucks) * route["truck_cost"]
        if not detail:
            continue
        detail["timeline"][day]["trucks"] += trucks
        detail["loads"].append(
            {
                "date": dates[day],
                "dc": route["dc"],
                "lane": lane,
                "trucks": trucks,
                "cases": cases,
                "drops": len(stops),
                "truck_capacity": trucks * size,
                "load_pct": 100 * cases / (trucks * size) if trucks else None,
                "truck_cents": freight,
                "drop_cents": drop,
                "trucks_saved": separate - trucks,
                "truck_savings_cents": (separate - trucks) * route["truck_cost"],
            }
        )
        used, previous = 0, None
        for outlet, sku, asked, qty in sorted(lines):
            if dedicated and previous != outlet:
                used = ((used + size - 1) // size) * size
            detail["manifest"].append(
                {
                    "date": dates[day],
                    "arrival": dates[day + route["lead_days"]],
                    "lane": lane,
                    "dc": route["dc"],
                    "outlet": outlet,
                    "sku": sku,
                    "requested": asked,
                    "cases": qty,
                    "first_truck": used // size + 1 if qty else None,
                    "last_truck": (used + qty - 1) // size + 1 if qty else None,
                }
            )
            used += qty
            previous = outlet
        if (used + size - 1) // size != trucks:
            raise RuntimeError("truck assignment mismatch")


def _simulate(network, policy, target, detailed=False, focus=None):
    dates, depots, sources, lanes, groups = network
    key, label, cadence = policy
    totals = dict.fromkeys(
        (
            "production_cents",
            "made",
            "shipped",
            "tier_cases",
            "opening_value_cents",
            "ending_value_cents",
            "consumed_cents",
            "ending_dc",
            "ending_store",
            "demand",
            "filled",
            "dc_holding_cents",
            "store_holding_cents",
            "truck_cents",
            "drop_cents",
            "trucks",
            "drops",
            "truck_capacity",
            "trucks_saved",
            "truck_savings_cents",
        ),
        0,
    )
    detail = {}
    if detailed:
        detail = {
            "stores": [],
            "production": [],
            "manifest": [],
            "loads": [],
            "stockouts": [],
            "timeline": [
                {
                    "date": day,
                    "demand": 0,
                    "filled": 0,
                    "lost": 0,
                    "affected_outlets": set(),
                    "made": 0,
                    "shipped": 0,
                    "trucks": 0,
                    "received": 0,
                    "dc_stock": 0,
                    "store_stock": 0,
                }
                for day in dates
            ],
        }
    if detailed and focus:
        detail.update(_focus=focus, card=[])
    requests, affected = defaultdict(list), set()
    opening_dc = opening_store = 0
    for source_id, source in sorted(sources.items()):
        opening_dc += source["on_hand"]
        stores = [_Outlet(row) for row in groups.get(source_id, ())]
        before_qty, before_cost = totals["made"], totals["production_cents"]
        _warehouse(source, stores, cadence, dates, requests, totals, detail)
        # A period weighted-average proxy per DC/SKU. Opening stock has no price history.
        opening = source["on_hand"] + sum(s.row["on_hand"] for s in stores)
        opening_cost = opening * source["unit_cost"]
        available = opening + totals["made"] - before_qty
        value = opening_cost + totals["production_cents"] - before_cost
        sold = sum(s.filled for s in stores)
        consumed = (sold * value + available // 2) // available if available else 0
        totals["opening_value_cents"] += opening_cost
        totals["ending_value_cents"] += value - consumed
        totals["consumed_cents"] += consumed
        for store in stores:
            opening_store += store.row["on_hand"]
            totals["demand"] += sum(store.row["demand"])
            totals["ending_store"] += store.stock
            totals["filled"] += store.filled
            totals["store_holding_cents"] += store.holding
            if store.first is not None:
                affected.add(store.row["outlet"])
            if detail:
                detail["stores"].append(store.summary(dates))
    _trucks(requests, lanes, key == "dedicated", dates, totals, detail)
    demand, filled = totals["demand"], totals["filled"]
    if (
        opening_dc + totals["made"] != totals["shipped"] + totals["ending_dc"]
        or opening_store + totals["shipped"] != filled + totals["ending_store"]
    ):
        raise RuntimeError("case conservation failed")
    if detail:
        inventory = opening_dc + opening_store
        transit = 0
        for row in detail["timeline"]:
            row["affected_outlets"] = len(row["affected_outlets"])
            transit += row["shipped"] - row["received"]
            row["in_transit"] = transit
            inventory += row["made"] - row["filled"]
            if transit < 0 or inventory != row["dc_stock"] + row["store_stock"] + transit:
                raise RuntimeError("daily case balance failed")
        for table in ("production", "stockouts"):
            detail[table].sort(key=lambda row: row["date"])

    fixed = sum(depot["daily_cost"] for depot in depots.values()) * len(dates)
    holding = totals["dc_holding_cents"] + totals["store_holding_cents"]
    cost = sum(
        (fixed, holding, totals["production_cents"], totals["truck_cents"], totals["drop_cents"])
    )
    adjustment = totals["opening_value_cents"] - totals["ending_value_cents"]
    adjusted = cost + adjustment
    if max(cost, adjusted, *totals.values()) > 2**53 - 1:
        raise BadData("Charges exceed exact spreadsheet range. Split this network or date window.")
    return {
        "id": key,
        "label": label,
        "cadence_days": cadence,
        **totals,
        "affected_outlets": len(affected),
        "lost": demand - filled,
        "fill_pct": 100 * filled / demand if demand else None,
        "eligible": filled > 0 and filled * 10000 >= target * demand,
        "load_pct": 100 * totals["shipped"] / totals["truck_capacity"]
        if totals["trucks"]
        else None,
        "fixed_cents": fixed,
        "holding_cents": holding,
        "total_cents": cost,
        "opening_dc": opening_dc,
        "opening_store": opening_store,
        "inventory_change": totals["ending_dc"]
        + totals["ending_store"]
        - opening_dc
        - opening_store,
        "inventory_adjustment_cents": adjustment,
        "adjusted_total_cents": adjusted,
        "cost_per_case_cents": adjusted / filled if filled else None,
    }, detail


def _rank(plan):
    filled = plan["filled"]
    unit = Fraction(plan["adjusted_total_cents"], filled) if filled else float("inf")
    return (
        not plan["eligible"],
        0 if plan["eligible"] else plan["lost"],
        unit,
        plan["lost"],
        plan["total_cents"],
    )


def evaluate(payload: dict, selected: str = "", *, focus=None) -> dict:
    """Compare fixed dispatch policies across demand levels, detailing one plan."""
    network = _network(payload)
    scale = _number("scale_pct", payload.get("scale_pct", 100), 1, 500)
    target = _number("target_pct", payload.get("target_pct", 95), 0, 10000, 100)
    cadence = _number("cadence_days", payload.get("cadence_days", 3), 2, 14)
    policies = [("dedicated", "Dedicated daily", 1), ("daily", "Pooled daily", 1)]
    policies.extend((f"pool-{n}", f"Pooled every {n} days", n) for n in sorted({2, 3, 7, cadence}))
    choices = {p[0]: p for p in policies}
    if selected and selected not in choices:
        raise BadData("Unknown replenishment plan. Select a current policy.")
    if focus:
        if not selected:
            raise BadData("Select a delivery policy for this stock card.")
        _scale(network[-1], scale)
        _, detail = _simulate(network, choices[selected], target, True, focus)
        if not detail["card"]:
            raise BadData("Unknown outlet or SKU.")
        return {"rows": detail["card"]}
    volume = []
    for percent in sorted({50, 100, 150, 200, scale}):
        _scale(network[-1], percent)
        trial = [_simulate(network, p, target)[0] for p in policies]
        best = min(trial, key=_rank)
        volume.append({"scale_pct": percent, **best})
        if percent == scale:
            plans = trial
            winner = best
            selected = selected or best["id"]
            _, detail = _simulate(network, choices[selected], target, True)
    return {
        "model_version": MODEL_VERSION,
        "currency": payload["currency"],
        "scale_pct": scale,
        "target_pct": target / 100,
        "best_id": winner["id"],
        "selected": selected,
        "feasible": winner["eligible"],
        "plans": plans,
        "volume": volume,
        **detail,
    }
