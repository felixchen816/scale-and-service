"""Station inputs shared by the standalone factory and order simulations."""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction


def exact(value):
    """Treat decimal input as written, never as the float's binary expansion."""
    if type(value) is int:
        result = value
    elif isinstance(value, (float, Decimal, Fraction)):
        if isinstance(value, Decimal) and (
            not value.is_finite() or value.as_tuple().exponent < -18 or value.adjusted() > 12
        ):
            raise ValueError("unsupported decimal input")
        try:
            result = Fraction(str(value))
        except (ValueError, OverflowError):
            raise ValueError("number must be finite") from None
        if result.denominator > 10**18 or (
            not isinstance(value, Fraction) and 10**18 % result.denominator
        ):
            raise ValueError("at most 18 decimal places are supported")
        if result.denominator == 1:
            result = result.numerator
    else:
        raise ValueError("a number is required")
    if abs(result) > 10**12:
        raise ValueError("number exceeds range")
    return result


def schedule_changes(default, windows, *, allow_zero=False):
    """Build transitions. Adjacent windows can share an endpoint."""
    if not isinstance(windows, (tuple, list)) or len(windows) > 128:
        raise ValueError("expected at most 128 schedule windows")
    base = exact(default)
    changes = {0: base}
    if base < 0 or (base == 0 and not allow_zero):
        raise ValueError("invalid base rate or process time")
    for window in windows:
        if not isinstance(window, dict) or set(window) != {"start", "end", "value"}:
            raise ValueError("windows require start, end and value")
        if any(type(window[k]) is not int for k in ("start", "end")):
            raise ValueError("schedule boundaries must be integer minutes")
    previous_end = 0
    for window in sorted(windows, key=lambda w: w["start"]):
        start, end, value = window["start"], window["end"], exact(window["value"])
        if start < previous_end or end <= start:
            raise ValueError("schedule windows must be nonnegative and cannot overlap")
        if value < 0 or (value == 0 and not allow_zero):
            raise ValueError("invalid scheduled rate or process time")
        changes[start], changes[end] = value, base
        previous_end = end
    return changes


@dataclass(frozen=True)
class Machine:
    """Identical parallel servers sharing a calendar and one waiting queue."""

    name: str
    process_time: float
    parallel_units: int = 1
    downtime_minutes: tuple = ()
    process_time_schedule: tuple = ()

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("machine name must not be empty")
        if exact(self.process_time) <= 0:
            raise ValueError("machine process_time must be positive")
        if type(self.parallel_units) is not int or not 1 <= self.parallel_units <= 128:
            raise ValueError("machine parallel_units must be between 1 and 128")
        if not isinstance(self.downtime_minutes, tuple) or any(
            type(d) is not int or d < 0 for d in self.downtime_minutes
        ):
            raise ValueError("machine downtime_minutes must be non-negative integers")
        if len(set(self.downtime_minutes)) != len(self.downtime_minutes):
            raise ValueError("duplicate downtime_minutes")
        if not isinstance(self.process_time_schedule, tuple):
            raise TypeError("machine process_time_schedule must be a tuple")
        schedule_changes(self.process_time, self.process_time_schedule)
