"""Public APIs for factory rate experiments and explicit order production."""

from fractions import Fraction
from itertools import pairwise

from .flow import simulate
from .machine import exact, schedule_changes

MODEL_VERSION = "fifo-2.0"
_RESERVED = {
    "minute",
    "completed",
    "arrivals",
    "cumulative_arrivals",
    "released",
    "__proto__",
    "constructor",
    "prototype",
}


def _validate(line, minutes, quantity):
    if type(minutes) is not int or not 0 <= minutes <= 100_000:
        raise ValueError("minutes must be a non-negative integer up to 100000")
    if len(line.machines) > 32:
        raise ValueError("at most 32 stations")
    names = set()
    for machine in line.machines:
        name = machine.name.strip().casefold()
        if name in _RESERVED or name in names:
            raise ValueError("duplicate or reserved machine name")
        names.add(name)
        if len(machine.downtime_minutes) > 10_000:
            raise ValueError("at most 10000 downtime minutes per station")
    if quantity > 100_000 or quantity * len(line.machines) > 500_000:
        raise ValueError("limit of 100000 units and 500000 station visits")


def validate_rate(line, minutes, arrival_rate, arrival_schedule=()):
    """Check all demand including surges before allocating a single unit."""
    _validate(line, minutes, 0)
    changes = schedule_changes(arrival_rate, arrival_schedule, allow_zero=True)
    times = sorted({t for t in changes if t < minutes} | {minutes})
    demand = sum((end - start) * changes[start] for start, end in pairwise(times))
    _validate(line, minutes, int(demand))


def _summary(line, minutes, metrics):
    return {
        "model_version": MODEL_VERSION,
        "line": line.line_name,
        "minutes": minutes,
        "throughput_per_hour": metrics["completed"] * 60 / minutes if minutes else 0,
        "demand_per_hour": metrics["arrivals"] * 60 / minutes if minutes else 0,
        "bottleneck_machine": line.bottleneck_machine.name,
        "bottleneck_process_time": line.bottleneck_process_time,
        "line_capacity_per_hour": line.capacity_per_hour,
        **metrics,
    }


def simulate_production_line(line, minutes, arrival_rate, arrival_schedule=()):
    """Accrue the scheduled rate at each minute's start and release whole units."""
    validate_rate(line, minutes, arrival_rate, arrival_schedule)
    changes = schedule_changes(arrival_rate, arrival_schedule, allow_zero=True)
    rate = changes[0]
    residual = Fraction(0)
    batches, rates = {}, []
    for minute in range(minutes):
        rate = changes.get(minute, rate)
        quantity, residual = divmod(residual + rate, 1)
        if quantity:
            batches[minute] = [(f"rate-{minute}", quantity)]
        rates.append(float(rate))

    metrics = simulate(line, minutes, batches, rates)
    metrics.update(
        arrival_rate=arrival_rate,
        arrival_schedule=tuple(arrival_schedule),
        arrival_residual=float(residual),
        arrival_residual_exact=str(residual),
    )
    return _summary(line, minutes, metrics)


def simulate_orders(line, minutes, orders, *, history=True):
    """Run only the given orders. Exact fractional times are returned in job traces."""
    _validate(line, minutes, 0)
    batches, seen = {}, set()
    total = 0
    for order in orders:
        name = order["id"]
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError("orders require unique non-empty string IDs")
        seen.add(name)
        release, quantity = exact(order["release"]), order["quantity"]
        if not 0 <= release < minutes:
            raise ValueError("release must be in [0, minutes)")
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        total += quantity
        batches.setdefault(release, []).append((name, quantity))
    _validate(line, minutes, total)
    return _summary(line, minutes, simulate(line, minutes, batches, history=history))
