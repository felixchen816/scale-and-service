"""Shared-station batch planning over normalized integer seconds and cents."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from heapq import heappop, heappush
from math import ceil

MODEL_VERSION = "dispatch-1.0"


def _check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


class _Calendar:
    """Map real timestamps to working seconds and back across closed periods."""

    def __init__(self, start, end, stops):
        self.starts, self.ends, self.credits = [], [], []
        self.budget = 0
        cursor = start
        # The sentinel closes the last available interval.
        for left, right in [*sorted(stops), (end, end)]:
            if cursor < min(end, left):
                self.starts.append(cursor)
                self.ends.append(min(end, left))
                self.budget += self.ends[-1] - cursor
                self.credits.append(self.budget)
            cursor = max(right, cursor)
            if cursor >= end:
                break

    def available(self, now):
        i = bisect_right(self.starts, now) - 1
        return i >= 0 and now < self.ends[i]

    def credit(self, now):
        i = bisect_right(self.starts, now) - 1
        return 0 if i < 0 else self.credits[i] - max(0, self.ends[i] - now)

    def serve(self, now, seconds):
        target = self.credit(now) + seconds
        if target > self.budget:
            return None, seconds - (target - self.budget)
        # Exact completion at the start of an outage counts.
        i = bisect_left(self.credits, target)
        return self.ends[i] - (self.credits[i] - target), seconds


class _Station:
    """A lot holds one server through setup, run time and any pauses."""

    def __init__(self, name, servers, calendar):
        self.name = name
        self.calendar = calendar
        self.servers = servers
        self.free = list(range(1, servers + 1))
        self.busy = {}
        self.queue = []
        self.waiting_units = self.serving_units = 0
        self.peak = self.busy_seconds = 0

    def enqueue(self, i, priority, quantity):
        heappush(self.queue, (priority, i, quantity))
        self.waiting_units += quantity

    def dispatch(self, now, events, traces):
        if self.calendar.available(now):
            while self.queue and self.free:
                _, i, quantity = heappop(self.queue)
                step = traces[i][-1]
                server = heappop(self.free)
                _check(step["start"] is None and server not in self.busy, "double booking")
                _check(step["ready"] <= now, "negative queue time")
                self.busy[server] = i
                self.waiting_units -= quantity
                self.serving_units += quantity
                finish, earned = self.calendar.serve(now, step["service_seconds"])
                step.update(start=now, server=server, finish=finish, earned_seconds=earned)
                self.busy_seconds += earned
                if finish is not None:
                    heappush(events, (finish, i))
        self.peak = max(self.peak, len(self.queue))

    def complete(self, now, i, step, quantity):
        server = step["server"]
        _check(self.busy.pop(server) == i and step["finish"] == now, "incorrect assignment")
        earned = self.calendar.credit(now) - self.calendar.credit(step["start"])
        _check(earned == step["service_seconds"], "unearned completion")
        heappush(self.free, server)
        self.serving_units -= quantity

    def report(self, demand):
        budget = self.calendar.budget * self.servers
        _check(0 <= self.busy_seconds <= budget, "service exceeds calendar")
        return {
            "station": self.name,
            "servers": self.servers,
            "demand_seconds": demand,
            "budget_seconds": budget,
            "busy_seconds": self.busy_seconds,
            "utilization": self.busy_seconds / budget if budget else 0,
            "peak_queue": self.peak,
            "final_queue": len(self.queue),
            "in_service": len(self.busy),
            "wip": self.waiting_units + self.serving_units,
        }


def _inputs(data):
    stops = defaultdict(list)
    for stop in data["stops"]:
        stops[stop["station"]].append((stop["start"], stop["end"]))
    calendars = {
        s["station"]: _Calendar(data["as_of"], data["horizon"], stops[s["station"]])
        for s in data["stations"]
    }
    by_sku = defaultdict(list)
    for op in sorted(data["routes"], key=lambda op: op["step"]):
        by_sku[op["sku"]].append(op)
    routes, demand = [], defaultdict(int)
    for order in data["orders"]:
        route = []
        if order["ready"] is None:
            for op in by_sku[order["sku"]][order["step"] - 1 :]:
                # Round only once, after exact batch arithmetic.
                seconds = ceil(op["setup"] + order["quantity"] * op["unit"])
                if seconds <= 0:
                    raise ValueError("each operation must require positive service")
                route.append((op["station"], op["step"], seconds))
                demand[op["station"]] += seconds
            if not route or order["release"] >= data["horizon"]:
                raise ValueError("unfinished lot needs a route and release before horizon")
        routes.append(route)
    return calendars, routes, demand


def _schedule(data, inputs, policy, change):
    calendars, routes, demand = inputs
    orders = data["orders"]
    stations, events = {}, []
    names = list(calendars)
    for key, s in enumerate(data["stations"], start=1):
        name = s["station"]
        count = change["servers"] if change and change["station"] == name else s["servers"]
        stations[name] = _Station(name, count, calendars[name])
        # Negative indices wake waiting work centers on reopening.
        for t in calendars[name].starts:
            heappush(events, (t, -key))

    ready = [o["ready"] for o in orders]
    traces = [[] for _ in orders]
    fixed = released = produced = 0
    for i, order in enumerate(orders):
        if order["ready"] is not None:
            fixed += order["quantity"]
        else:
            heappush(events, (max(order["release"], data["as_of"]), i))

    while events:
        now = events[0][0]
        changed = set()
        # Collect every completion and release at this instant before selecting lots.
        while events and events[0][0] == now:
            _, i = heappop(events)
            if i < 0:
                changed.add(names[-i - 1])
                continue
            order = orders[i]
            quantity = order["quantity"]
            trace = traces[i]
            if trace:
                previous = trace[-1]
                station = stations[previous["station"]]
                station.complete(now, i, previous, quantity)
                changed.add(station.name)
                if len(trace) == len(routes[i]):
                    produced += quantity
                    ready[i] = now + order["pack"]
                    continue
                queued = now
            else:
                released += quantity
                queued = order["release"]  # Keep the original sequence of pre-shift backlog.

            name, number, seconds = routes[i][len(trace)]
            trace.append(
                {
                    "station": name,
                    "step": number,
                    "ready": now,
                    "server": None,
                    "start": None,
                    "finish": None,
                    "service_seconds": seconds,
                    "earned_seconds": 0,
                }
            )
            priority = (order["promise"] if policy == "EDD" else 0, queued)
            stations[name].enqueue(i, priority, quantity)
            changed.add(name)

        for name in sorted(changed):
            stations[name].dispatch(now, events, traces)
        wip = sum(s.waiting_units + s.serving_units for s in stations.values())
        _check(produced + wip == released, "unit conservation failed")

    _check(fixed + released == sum(o["quantity"] for o in orders), "missing order")
    _check(
        released - produced
        == sum(o["quantity"] for o, t in zip(orders, ready, strict=True) if t is None),
        "lot conservation failed",
    )
    metrics = {
        "units": fixed + produced,
        "fixed_units": fixed,
        "produced_units": produced,
        "wip": released - produced,
        "stations": [s.report(demand[s.name]) for s in stations.values()],
    }
    return ready, traces, metrics


class _Service:
    """Suffix minima handle non-monotone booking cutoffs relative to departures."""

    def __init__(self, quotes):
        self.quotes = sorted(quotes, key=lambda q: q["cutoff"])
        self.cutoffs = [q["cutoff"] for q in self.quotes]
        self.departures = sorted((q["departure"], q["cutoff"]) for q in self.quotes)
        self.earliest = self.quotes.copy()
        for i in range(len(self.quotes) - 2, -1, -1):
            self.earliest[i] = min(
                self.quotes[i],
                self.earliest[i + 1],
                key=lambda q: (q["departure"], q["cents"], q["transit"]),
            )

    def quote(self, gate):
        i = bisect_left(self.cutoffs, gate)
        if i == len(self.cutoffs):
            return None, self.cutoffs[-1]
        q = self.earliest[i]
        j = bisect_left(self.departures, (q["departure"],))
        return q, self.departures[j - 1][1] if j else None


def _index(data):
    lanes = defaultdict(lambda: defaultdict(list))
    for q in data["quotes"]:
        lanes[q["lane"]][q["service"]].append(q)
    return {
        lane: {service: _Service(quotes) for service, quotes in services.items()}
        for lane, services in lanes.items()
    }


def _options(data, order, ready, by_lane):
    services = by_lane.get(order["lane"], {})
    names = set(services)
    if order["service"]:
        names.add(order["service"])
    gate = None if ready is None else max(data["as_of"], ready) + data["buffer"]
    for service in sorted(names):
        q = missed = None
        if gate is not None and service in services:
            q, missed = services[service].quote(gate)
        arrival = q["departure"] + q["transit"] if q else None
        yield {
            "service": service,
            "cutoff": q["cutoff"] if q else None,
            "departure": q["departure"] if q else None,
            "arrival": arrival,
            "freight_cents": q["cents"] if q else None,
            "slack": q["cutoff"] - gate if q else None,
            "late_seconds": max(0, arrival - order["promise"]) if q else None,
            "missed": missed is not None,
            "missed_cutoff": missed,
        }


def options(data: dict, order_id: str, ready: int | None) -> list[dict]:
    """Inspect one packed timestamp against every service on its lane."""
    orders = {o["id"]: o for o in data["orders"]}
    return list(_options(data, orders[order_id], ready, _index(data)))


def _select(order, ready, trace, choices, requested):
    current = order["service"]
    preferred = next((q for q in choices if q["service"] == current), None)
    if requested and preferred:
        chosen = preferred
    else:

        def score(q):
            return (
                0 if requested else q["late_seconds"],
                q["freight_cents"],
                q["service"] != current,
                q["arrival"],
                q["service"],
            )

        chosen = min((q for q in choices if q["arrival"] is not None), key=score, default=None)
        if chosen is None:
            chosen = preferred or max(
                (q for q in choices if q["missed"]), key=lambda q: q["missed_cutoff"], default=None
            )
    if chosen is None:
        chosen = {
            "service": None,
            "cutoff": None,
            "departure": None,
            "arrival": None,
            "slack": None,
            "late_seconds": None,
            "freight_cents": None,
            "missed_cutoff": None,
            "missed": False,
        }

    if ready is None:
        status = "Pending"
        op = trace[-1]
        reason = "Queued at" if op["start"] is None else "Still processing at"
        reason += f" {op['station']} at the horizon."
        action = "Review remaining work before committing a pickup."
    elif chosen["arrival"] is None:
        status = "Unserved"
        reason = "No eligible quote for this lane and service."
        if chosen["missed"]:
            reason = "All quoted cutoffs for this service have passed or are too early."
        action = "Check alternate services or obtain a later pickup."
    elif chosen["late_seconds"]:
        status = "Late"
        reason = (
            "A cutoff was missed. The next pickup projects a late delivery."
            if chosen["missed"]
            else "The earliest eligible departure arrives after the promise."
        )
        action = "Review freight alternatives or renegotiate delivery."
    else:
        status = "On time"
        reason = "The first eligible pickup meets the promise."
        if current and chosen["service"] != current:
            if preferred["arrival"] is None:
                reason = "The requested service has no usable pickup."
            elif preferred["late_seconds"]:
                reason = "Switching service avoids a late delivery."
            else:
                reason = "A lower quote also meets the promise."
        action = (
            "Confirm the pickup before cutoff."
            if chosen["slack"]
            else "Protect this pickup. No cutoff margin."
        )
    return {
        "id": order["id"],
        "ready": ready,
        **chosen,
        "status": status,
        "reason": reason,
        "action": action,
        "trace": trace,
    }


def _plan(key, label, policy, change, metrics, orders):
    on_time = sum(row["status"] == "On time" for row in orders)
    opened = sum(row["arrival"] is None for row in orders)
    freight = sum(row["freight_cents"] or 0 for row in orders)
    charge = change["cents"] if change else 0
    return {
        "id": key,
        "label": label,
        "policy": policy,
        "change": change,
        **metrics,
        "on_time": on_time,
        "open": opened,
        "late_seconds": sum(row["late_seconds"] or 0 for row in orders),
        "capacity_cents": charge,
        "freight_cents": freight,
        "total_cents": None if opened else charge + freight,
        "orders": orders,
    }


def dispatch(data: dict) -> dict:
    """Evaluate the requested plan, two priorities and one capacity change at a time."""
    inputs = _inputs(data)
    services = _index(data)
    plans = []
    servers = {s["station"]: s["servers"] for s in data["stations"]}
    for index, variant in enumerate([None, *data["changes"]]):
        change = {**variant, "before_servers": servers[variant["station"]]} if variant else None
        for policy in ("FIFO", "EDD"):
            ready, traces, metrics = _schedule(data, inputs, policy, change)
            baseline = policy == "FIFO" and not change
            requested, selected = [], []
            for order, t, trace in zip(data["orders"], ready, traces, strict=True):
                choices = list(_options(data, order, t, services))
                if baseline:
                    requested.append(_select(order, t, trace, choices, True))
                selected.append(_select(order, t, trace, choices, False))
            if baseline:
                plans.append(_plan("requested", "Requested", policy, None, metrics, requested))
            key = policy.lower()
            label = "FIFO" if policy == "FIFO" else "Earliest due"
            if change:
                key += f"-{index}"
                label += f" · {change['station']} × {change['servers']}"
            plans.append(_plan(key, label, policy, change, metrics, selected))

    best = min(
        plans,
        key=lambda p: (
            -p["on_time"],
            p["open"],
            p["late_seconds"],
            p["capacity_cents"] + p["freight_cents"],
        ),
    )
    if best is not plans[0]:
        for before, after in zip(plans[0]["orders"], best["orders"], strict=True):
            if (
                before["status"] != "On time"
                and after["status"] == "On time"
                and before["service"] == after["service"]
            ):
                after["reason"] = (
                    "The revised schedule makes an on-time pickup possible on the same service."
                )
    return {
        "model_version": MODEL_VERSION,
        "best_id": best["id"],
        "feasible": bool(data["orders"]) and best["on_time"] == len(data["orders"]),
        "plans": plans,
    }
