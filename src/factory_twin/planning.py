"""Enumerate matched production and shipping plans. All comparisons happen here."""

import json
from fractions import Fraction
from hashlib import sha256
from itertools import product
from typing import Literal

from pydantic import BaseModel

from .inputs import Change, Order, Scenario, Service
from .line import ProductionLine
from .machine import Machine
from .multi_stage import MODEL_VERSION, simulate_orders


class Step(BaseModel):
    station: str
    server: int | None
    ready: float
    start: float | None
    finish: float | None


class Job(BaseModel):
    id: str
    order_id: str
    release: float
    finish: float | None
    steps: list[Step]


class Run(BaseModel):
    label: str
    diff: dict
    capacity_cents: int
    jobs: list[Job]
    completed: int
    total_wip: int
    throughput_per_hour: float
    line_capacity_per_hour: float
    bottleneck_machine: str
    final_queue_lengths: dict[str, int]
    max_queue_lengths: dict[str, int]
    in_service: dict[str, int]


class Shipment(BaseModel):
    id: str
    service: str | None
    finish: float | None
    ready: float | None
    pickup: float | None
    arrival: float | None
    promise: float
    late_minutes: float | None
    promise_beyond_horizon: bool
    arrival_beyond_horizon: bool
    freight_cents: int | None
    status: Literal["On time", "Late", "Unserved", "Pending"]
    reason: str


class Plan(BaseModel):
    id: str
    run: int
    label: str
    freight: str
    shipments: list[Shipment]
    input_diff: dict
    capacity_cents: int
    freight_cents: int | None
    total_cents: int | None
    on_time: int
    order_count: int
    open_orders: int
    late_minutes: float
    feasible: bool
    extra_cents_per_gain: float | None = None


class Result(BaseModel):
    scenario: Scenario
    fingerprint: str
    model_version: str
    units: str = "elapsed minutes, units, USD cents, units/hour"
    caveats: str = (
        "Fictional orders and simulated rates. Best among tested plans only. Deterministic FIFO, "
        "unlimited buffers, one shipment per order. Delivery is projected. No shared truck limits, "
        "unmodeled delays or other charges. Null costs are unknown."
    )
    runs: list[Run]
    plans: list[Plan]
    baseline_id: str
    best_id: str | None
    nearest_ids: list[str]
    tied_ids: list[str]
    alternative_id: str | None
    difference_cents: int | None
    reference_cents: int | None
    change_freight_cents: int | None
    break_even_cents: int | None
    explanation: str
    sensitivity: list[dict]


def money(cents):
    if cents is None:
        return "—"
    if cents % 100 == 0:
        return f"${int(cents) // 100:,}"
    return f"${cents / 100:,.2f}"


def minute(n):
    return "—" if n is None else f"{float(n):.6f}".rstrip("0").rstrip(".")


def exact(n):
    return Fraction(str(n))


def _label(station, count):
    if station.lower() == "press":
        return f"{count} press" + ("es" if count != 1 else "")
    return f"{station} × {count}"


def _production(s: Scenario, change: Change | None):
    machines = []
    diff = {}
    label = "Unchanged"
    for m in s.machines:
        data = m.model_dump()
        if change and change.station == m.name:
            parallel = change.kind == "parallel"
            field = "parallel_units" if parallel else "process_time"
            value = int(change.value) if parallel else change.value
            diff[f"{m.name}.{field}"] = {"before": data[field], "after": value}
            data[field] = value
            label = _label(m.name, value) if parallel else f"{m.name} at {minute(value)} min"
        elif not change and s.changes and s.changes[0].station == m.name:
            label = _label(m.name, m.parallel_units)
        # A speed upgrade only affects base service. Scheduled overrides stay absolute.
        data["process_time_schedule"] = tuple(data["process_time_schedule"])
        data["downtime_minutes"] = tuple(data["downtime_minutes"])
        machines.append(Machine(**data))
    metrics = simulate_orders(
        ProductionLine(s.name, machines),
        s.minutes,
        [o.model_dump() for o in s.orders],
        history=False,
    )
    finishes = {}
    for order in s.orders:
        times = [job["finish"] for job in metrics["jobs"] if job["order_id"] == order.id]
        if len(times) != order.quantity:
            raise RuntimeError("unit count mismatch")
        finishes[order.id] = None if None in times else max(times)
    return Run(
        label=label, diff=diff, capacity_cents=change.cents if change else 0, **metrics
    ), finishes


def _ship(o: Order, service: Service | None, finish, horizon):
    ready = pickup = arrival = late = None
    status, reason = "Pending", "Production incomplete at the shift boundary."
    if finish is not None:
        ready = exact(finish) + exact(o.pack)
        status, reason = "Unserved", "No eligible service for this order."
        if service:
            departures = [exact(p) for p in service.pickups]
            pickup = next((p for p in departures if p >= ready), None)
            if pickup is None:
                reason = f"No {service.id} pickup at or after minute {minute(ready)}."
            else:
                arrival = pickup + exact(service.transit)
                late = max(0, arrival - exact(o.promise))
                status = "Late" if late else "On time"
                reason = (
                    f"Projected {minute(late)} min late."
                    if late
                    else "Projected delivery meets the promise."
                )
                if pickup > departures[0]:
                    reason = (
                        f"Packed at {minute(ready)}, after the {minute(departures[departures.index(pickup) - 1])} cutoff, "
                        f"so pickup moves to {minute(pickup)}. " + reason
                    )
    shipment = Shipment(
        id=o.id,
        service=service.id if service else None,
        finish=finish,
        ready=ready,
        pickup=pickup,
        arrival=arrival,
        promise=o.promise,
        late_minutes=late,
        promise_beyond_horizon=o.promise > horizon,
        arrival_beyond_horizon=arrival is not None and arrival > horizon,
        freight_cents=service.cents if pickup is not None else None,
        status=status,
        reason=reason,
    )
    return shipment, late or 0


def _enumerate(s, runs, finishes):
    services = {opt.id: opt for opt in s.services}
    plans = []
    exact_lateness = {}
    for i, run in enumerate(runs):
        choices = [
            [
                _ship(o, services.get(key), finishes[i][o.id], s.minutes)
                for key in o.services or [None]
            ]
            for o in s.orders
        ]
        for selection in product(*choices):
            shipments = [sh for sh, _ in selection]
            on_time = sum(sh.status == "On time" for sh in shipments)
            opened = sum(sh.arrival is None for sh in shipments)
            freight = None if opened else sum(sh.freight_cents for sh in shipments)
            ids = {sh.service or "None" for sh in shipments}
            name = next(iter(ids)) if len(ids) == 1 else ("Mixed" if ids else "No orders")
            key = f"P{len(plans) + 1:02d}"
            exact_lateness[key] = sum(t for _, t in selection)
            changes = run.diff.copy()
            if run.capacity_cents:
                changes["capacity_cents"] = {"before": 0, "after": run.capacity_cents}
            for order, sh in zip(s.orders, shipments, strict=True):
                if order.services and sh.service != order.services[0]:
                    changes[f"{order.id}.service"] = {
                        "before": order.services[0],
                        "after": sh.service,
                    }
            plan = Plan(
                input_diff=changes,
                id=key,
                run=i,
                label=f"{run.label} + {name}",
                freight=name,
                shipments=shipments,
                capacity_cents=run.capacity_cents,
                freight_cents=freight,
                total_cents=None if opened else run.capacity_cents + freight,
                on_time=on_time,
                order_count=len(shipments),
                open_orders=opened,
                late_minutes=exact_lateness[key],
                feasible=bool(shipments) and on_time == len(shipments),
            )
            if (
                plans
                and on_time > plans[0].on_time
                and plan.total_cents is not None
                and plans[0].total_cents is not None
            ):
                plan.extra_cents_per_gain = (plan.total_cents - plans[0].total_cents) / (
                    on_time - plans[0].on_time
                )
            plans.append(plan)
    # Stable ties prefer unchanged, then the entered order of changes and services.
    ranked = sorted(
        plans,
        key=lambda p: (
            -p.on_time,
            p.open_orders,
            exact_lateness[p.id],
            p.total_cents if p.total_cents is not None else float("inf"),
        ),
    )
    return plans, ranked


def _reason(s, best, plans):
    if not s.orders:
        return "Add an order to compare production and shipping."
    if not best:
        return "No tested combination meets every promise. Inspect the nearest alternatives below."
    if len(s.orders) > 1:
        return f"All {best.order_count} orders meet their promises at the lowest tested cost."
    choice = best.shipments[0]
    # Explain a lost cutoff using the actual first-service counterfactual.
    first = s.orders[0].services[0]
    rivals = [p for p in plans if p.freight == first and p.shipments[0].ready is not None]
    if choice.service != first and rivals:
        earliest = min(p.shipments[0].ready for p in rivals)
        svc = next(o for o in s.services if o.id == first)
        if svc.pickups and earliest > svc.pickups[0] and not any(p.feasible for p in rivals):
            return (
                f"Even the fastest line is ready at minute {minute(earliest)}, missing the "
                f"{first} pickup at {minute(svc.pickups[0])}, so use {choice.service}."
            )
    if choice.ready == choice.pickup and choice.arrival == choice.promise:
        return (
            f"The last unit is packed exactly at the minute {minute(choice.pickup)} cutoff. "
            f"Delivery is projected right on time at minute {minute(choice.arrival)}."
        )
    return (
        f"Ready at minute {minute(choice.ready)} for pickup at {minute(choice.pickup)}. "
        f"Projected arrival at minute {minute(choice.arrival)} meets the deadline of minute {minute(choice.promise)}."
    )


def _sensitivity(s, runs, finishes):
    if not s.orders or not s.services or not s.services[0].pickups:
        return []
    svc = s.services[0]
    values = []
    for offset in (-1, 0, 1):
        t = exact(svc.pickups[0]) + offset
        if not 0 <= t <= 43200 or (len(svc.pickups) > 1 and t >= exact(svc.pickups[1])):
            continue
        service = svc.model_copy(update={"pickups": [float(t), *svc.pickups[1:]]})
        variant = s.model_copy(update={"services": [service, *s.services[1:]]})
        _, ranked = _enumerate(variant, runs, finishes)
        winner = ranked[0] if ranked[0].feasible else None
        values.append(
            {
                "pickup": float(t),
                "plan": winner.label if winner else "No feasible plan",
                "id": winner.id if winner else None,
                "cents": winner.total_cents if winner else None,
            }
        )
    return values


def compare(s: Scenario, *, baseline_only=False) -> Result:
    variants = [None] if baseline_only else [None, *s.changes]
    runs, finishes = zip(*(_production(s, change) for change in variants))
    plans, ranked = _enumerate(s, runs, finishes)
    feasible = [p for p in ranked if p.feasible]
    best = feasible[0] if feasible else None
    other = next((p for p in feasible if p.run != best.run), None) if best else None
    if not other and len(feasible) > 1:
        other = feasible[1]
    # A threshold for the first intervention vs all plans without that intervention.
    changed = next((p for p in feasible if p.run == 1), None)
    reference = next((p for p in feasible if p.run != 1), None)
    threshold = reference.total_cents - changed.freight_cents if reference and changed else None
    payload = json.dumps(s.model_dump(), sort_keys=True, separators=(",", ":")).encode()
    return Result(
        scenario=s,
        model_version=MODEL_VERSION,
        fingerprint=sha256(payload).hexdigest(),
        runs=runs,
        plans=plans,
        baseline_id=plans[0].id,
        best_id=best.id if best else None,
        nearest_ids=[p.id for p in ranked[:3]] if s.orders and not best else [],
        tied_ids=[p.id for p in feasible if p.total_cents == best.total_cents] if best else [],
        alternative_id=other.id if other else None,
        difference_cents=other.total_cents - best.total_cents if other else None,
        reference_cents=reference.total_cents if reference else None,
        change_freight_cents=changed.freight_cents if changed else None,
        break_even_cents=threshold,
        explanation=_reason(s, best, plans),
        sensitivity=[] if baseline_only else _sensitivity(s, runs, finishes),
    )
