"""The single public, versioned order-scenario contract. No implicit rate arrivals."""

import json
from decimal import Decimal
from math import prod
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

MAX_BYTES = 65536
MAX_PLANS = 96
MAX_STEPS = 2400
RESERVED = {
    "minute",
    "completed",
    "arrivals",
    "cumulative_arrivals",
    "released",
    "__proto__",
    "constructor",
    "prototype",
}


def _identifier(value: str) -> str:
    if value.lower() in RESERVED or value != value.strip():
        raise ValueError("reserved name or leading/trailing whitespace")
    return value


def _precision(value: float) -> float:
    if Decimal(str(value)) % Decimal("0.001"):
        raise ValueError("use at most three decimal places")
    return value


Name = Annotated[
    str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,39}$"), AfterValidator(_identifier)
]
Minute = Annotated[float, Field(ge=0, le=43200), AfterValidator(_precision)]
Duration = Annotated[float, Field(gt=0, le=1440), AfterValidator(_precision)]
Cents = Annotated[int, Field(ge=0, le=100_000_000)]
Boundary = Annotated[int, Field(ge=0, le=1440)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Window(Input):
    start: Boundary
    end: Boundary
    value: Duration


class Station(Input):
    name: Name
    process_time: Duration
    parallel_units: int = Field(default=1, ge=1, le=12)
    downtime_minutes: list[Boundary] = Field(default_factory=list, max_length=120)
    process_time_schedule: list[Window] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def windows(self) -> Self:
        if len(set(self.downtime_minutes)) != len(self.downtime_minutes):
            raise ValueError("downtime_minutes must be distinct")
        end = 0
        for w in self.process_time_schedule:
            if w.start < end or w.end <= w.start:
                raise ValueError("process_time_schedule needs ordered, non-overlapping start < end")
            end = w.end
        return self


class Service(Input):
    id: Name
    pickups: list[Minute] = Field(max_length=32)
    transit: Minute
    cents: Cents

    @model_validator(mode="after")
    def departures(self) -> Self:
        if self.pickups != sorted(set(self.pickups)):
            raise ValueError("pickups must be strictly increasing")
        return self


class Order(Input):
    id: Name
    quantity: int = Field(ge=1, le=200)
    release: Minute
    promise: Minute
    pack: Minute
    services: list[Name] = Field(max_length=5)


class Change(Input):
    station: Name
    kind: Literal["parallel", "faster"]
    value: Duration
    cents: Cents


class Scenario(Input):
    version: int = Field(ge=1, le=1)
    name: Name
    minutes: int = Field(ge=1, le=1440)
    machines: list[Station] = Field(min_length=1, max_length=6)
    orders: list[Order] = Field(max_length=8)
    services: list[Service] = Field(max_length=5)
    changes: list[Change] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def references_and_work(self) -> Self:
        for key, names in [
            ("machines", [m.name for m in self.machines]),
            ("services", [s.id for s in self.services]),
            ("orders", [o.id for o in self.orders]),
        ]:
            if len(names) != len({n.lower() for n in names}):
                raise ValueError(f"{key} must have unique identifiers")
        machines = {m.name: m for m in self.machines}
        for i, m in enumerate(self.machines):
            if any(t >= self.minutes for t in m.downtime_minutes) or any(
                w.end > self.minutes for w in m.process_time_schedule
            ):
                raise ValueError(f"machines.{i} downtime and schedule must fit inside the shift")
        seen = set()
        for i, c in enumerate(self.changes):
            m = machines.get(c.station)
            if not m:
                raise ValueError(f"changes.{i}.station must match a machine")
            if c.kind == "parallel" and not (
                c.value.is_integer() and m.parallel_units < c.value <= 12
            ):
                raise ValueError(f"changes.{i}.value must increase server count up to 12")
            if c.kind == "faster" and c.value >= m.process_time:
                raise ValueError(f"changes.{i}.value must reduce the base process time")
            identity = c.station, c.kind, c.value
            if identity in seen:
                raise ValueError(f"changes.{i} duplicates another production option")
            seen.add(identity)
        services = {s.id for s in self.services}
        for i, o in enumerate(self.orders):
            if o.release >= self.minutes:
                raise ValueError(f"orders.{i}.release must be before shift end")
            if o.release > o.promise:
                raise ValueError(f"orders.{i}.promise precedes release")
            if len(set(o.services)) != len(o.services) or not services.issuperset(o.services):
                raise ValueError(f"orders.{i}.services must be distinct service IDs from services")
        units = sum(o.quantity for o in self.orders)
        runs = len(self.changes) + 1
        if units > 200 or units * runs * len(machines) > MAX_STEPS:
            raise ValueError("orders exceed 200 units or 2400 unit-stages across line variants")
        if runs * prod(max(1, len(o.services)) for o in self.orders) > MAX_PLANS:
            raise ValueError(
                "orders and changes exceed 96 plans. Reduce eligible services or changes"
            )
        return self


def _object(pairs):
    result = {}
    for key, value in pairs:
        if not key.isascii() or not key.isprintable() or len(key) > 48:
            raise ValueError("invalid JSON field name")
        if key in result or key.lower() in {"__proto__", "prototype", "constructor"}:
            raise ValueError("duplicate or reserved JSON key")
        result[key] = value
    return result


def _numbers(value, path="scenario", depth=0):
    """Check original decimal tokens before conversion can erase unsupported precision."""
    if depth > 12:
        raise ValueError("scenario exceeds JSON nesting limit")
    if isinstance(value, Decimal):
        if not value.is_finite() or abs(value) > 100_000_000 or value.as_tuple().exponent < -3:
            raise ValueError(f"{path} requires a finite number with at most three decimal places")
        return float(value)
    if isinstance(value, dict):
        return {k: _numbers(v, f"{path}.{k}", depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_numbers(v, f"{path}.{i}", depth + 1) for i, v in enumerate(value)]
    return value


def parse_scenario(raw: bytes) -> Scenario:
    if len(raw) > MAX_BYTES:
        raise ValueError("scenario exceeds 64 KiB")
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_object,
            parse_constant=Decimal,
            parse_float=Decimal,
        )
        data = _numbers(data)
    except (UnicodeError, RecursionError, ArithmeticError, json.JSONDecodeError) as exc:
        raise ValueError(
            "expected valid UTF-8 JSON with finite numbers and limited nesting"
        ) from exc
    return Scenario.model_validate(data)


def example(name: Literal["teaching", "shift"]) -> Scenario:
    if name not in ("teaching", "shift"):
        raise ValueError("unknown example")
    return parse_scenario((Path(__file__).parent / "fixtures" / f"{name}.json").read_bytes())
