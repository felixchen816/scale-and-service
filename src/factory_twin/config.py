import json
import re
from decimal import Decimal
from pathlib import Path

from factory_twin.line import ProductionLine
from factory_twin.machine import Machine
from factory_twin.multi_stage import validate_rate
from factory_twin.multi_stage_comparison import MultiStageScenario

MAX_CONFIG_BYTES = 256 * 1024


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result or key.lower() in {"__proto__", "prototype", "constructor"}:
            raise ValueError(f"duplicate or reserved key: {key}")
        result[key] = value
    return result


def _decimal(token):
    number = Decimal(token)
    if (
        not number.is_finite()
        or abs(number) > 10**9
        or number.as_tuple().exponent < -18
        or Decimal(str(float(number))) != number
    ):
        raise ValueError("number out of range or unsupported precision")
    return float(number)


def _check_keys(data, allowed, label):
    extra = set(data) - allowed
    if extra:
        raise ValueError(f"unsupported {label} field: {min(extra)}")


def load_multi_stage_scenarios(path):
    """Load multi-stage scenario definitions from a JSON file."""
    with Path(path).open("rb") as config_file:
        raw = config_file.read(MAX_CONFIG_BYTES + 1)
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError("scenario config exceeds 256 KiB")
    try:
        scenario_definitions = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_fields,
            parse_float=_decimal,
            parse_constant=_decimal,
        )
    except (RecursionError, ArithmeticError) as exc:
        raise ValueError("unsupported JSON nesting or numeric precision") from exc

    if not isinstance(scenario_definitions, list):
        raise ValueError("scenario config must be a list")

    if not 1 <= len(scenario_definitions) <= 32:
        raise ValueError("provide between 1 and 32 scenarios")

    estimated_work = 0
    scenario_names = set()
    scenarios = []
    for scenario_definition in scenario_definitions:
        scenario = _build_multi_stage_scenario(scenario_definition)
        if scenario.name.casefold() in scenario_names:
            raise ValueError(f"duplicate scenario name: {scenario.name}")
        scenario_names.add(scenario.name.casefold())
        validate_rate(
            scenario.line, scenario.minutes, scenario.arrival_rate, scenario.arrival_schedule
        )
        for name, windows in [
            ("arrival_schedule", scenario.arrival_schedule),
            *((m.name, m.process_time_schedule) for m in scenario.line.machines),
        ]:
            if any(w["end"] > scenario.minutes for w in windows):
                raise ValueError(f"{name} schedule must fit inside the horizon")
        for machine in scenario.line.machines:
            if any(t >= scenario.minutes for t in machine.downtime_minutes):
                raise ValueError(f"{machine.name} downtime must fit inside the horizon")
        # Bound both event work and retained minute history, including idle runs.
        releases = scenario.minutes * scenario.arrival_rate + sum(
            (w["value"] - scenario.arrival_rate) * (w["end"] - w["start"])
            for w in scenario.arrival_schedule
        )
        estimated_work += (scenario.minutes + releases) * len(scenario.line.machines)
        if estimated_work > 1_000_000:
            raise ValueError("combined scenarios exceed one million stage-minutes plus unit-stages")
        scenarios.append(scenario)

    return scenarios


def _build_multi_stage_scenario(scenario_definition):
    if not isinstance(scenario_definition, dict):
        raise ValueError("each scenario must be an object")

    _check_keys(
        scenario_definition,
        {
            "name",
            "minutes",
            "arrival_rate",
            "arrival_schedule",
            "improvement_costs",
            "improvement_values",
            "machines",
        },
        "rate scenario",
    )
    name = _required_non_empty_string(scenario_definition, "name", "scenario")
    minutes = _optional_non_negative_number(scenario_definition, "minutes", 60)
    arrival_rate = _optional_non_negative_number(
        scenario_definition,
        "arrival_rate",
        1.0,
    )
    arrival_schedule = _optional_schedule_tuple(
        scenario_definition,
        "arrival_schedule",
        "scenario",
    )
    improvement_costs = _optional_positive_number_map(
        scenario_definition,
        "improvement_costs",
    )
    improvement_values = _optional_non_negative_number_map(
        scenario_definition,
        "improvement_values",
    )

    _check_keys(
        improvement_costs,
        {"reduce_process_time", "add_parallel_capacity", "reduce_arrivals"},
        "improvement_costs",
    )
    _check_keys(improvement_values, {"completed_part"}, "improvement_values")

    machine_definitions = scenario_definition.get("machines", [])
    if not isinstance(machine_definitions, list) or not machine_definitions:
        raise ValueError("scenario must define at least one machine")

    machines = [_build_machine(machine_definition) for machine_definition in machine_definitions]
    line = ProductionLine(name, machines)

    return MultiStageScenario(
        name=name,
        line=line,
        minutes=minutes,
        arrival_rate=arrival_rate,
        arrival_schedule=arrival_schedule,
        improvement_costs=improvement_costs,
        improvement_values=improvement_values,
    )


def _build_machine(machine_definition):
    if not isinstance(machine_definition, dict):
        raise ValueError("each machine must be an object")

    _check_keys(
        machine_definition,
        {"name", "process_time", "parallel_units", "downtime_minutes", "process_time_schedule"},
        "machine",
    )
    name = _required_non_empty_string(machine_definition, "name", "machine")
    process_time = _required_positive_number(
        machine_definition,
        "process_time",
        "machine",
    )
    parallel_units = _optional_positive_integer(
        machine_definition,
        "parallel_units",
        1,
        "machine",
    )
    downtime_minutes = _optional_non_negative_integer_tuple(
        machine_definition,
        "downtime_minutes",
        (),
        "machine",
    )
    process_time_schedule = _optional_schedule_tuple(
        machine_definition,
        "process_time_schedule",
        "machine",
    )
    return Machine(
        name=name,
        process_time=process_time,
        parallel_units=parallel_units,
        downtime_minutes=downtime_minutes,
        process_time_schedule=process_time_schedule,
    )


def _required_non_empty_string(data, field_name, object_name):
    value = data.get(field_name)
    if not isinstance(value, str) or not value.strip():
        if object_name == "scenario" and field_name == "name":
            raise ValueError("scenario name is required")
        raise ValueError(f"{object_name} {field_name} is required")
    value = value.strip()
    if not re.fullmatch(r"[\w][\w ./()&'-]{0,99}", value) or value.casefold() == "none":
        raise ValueError(f"invalid or reserved {object_name} {field_name}")
    return value


def _optional_non_negative_number(data, field_name, default):
    if field_name not in data:
        return default

    value = data[field_name]
    if not _is_number(value) or value < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return value


def _required_positive_number(data, field_name, object_name):
    if field_name not in data:
        raise ValueError(f"{object_name} {field_name} is required")

    value = data[field_name]
    if not _is_number(value) or value <= 0:
        raise ValueError(f"{object_name} {field_name} must be positive")
    return value


def _optional_positive_integer(data, field_name, default, object_name):
    if field_name not in data:
        return default

    value = data[field_name]
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{object_name} {field_name} must be positive")
    return value


def _optional_non_negative_integer_tuple(data, field_name, default, object_name):
    if field_name not in data:
        return default

    value = data[field_name]
    if not isinstance(value, list):
        raise ValueError(f"{object_name} {field_name} must be non-negative integers")

    if not all(
        isinstance(item, int) and not isinstance(item, bool) and item >= 0 for item in value
    ):
        raise ValueError(f"{object_name} {field_name} must be non-negative integers")
    return tuple(value)


def _optional_schedule_tuple(data, field_name, object_name):
    if field_name not in data:
        return ()

    value = data[field_name]
    if not isinstance(value, list):
        raise ValueError(f"{object_name} {field_name} must be schedule windows")

    windows = []
    for window in value:
        if not isinstance(window, dict):
            raise ValueError(f"{object_name} {field_name} must be schedule windows")

        _check_keys(window, {"start", "end", "value"}, field_name)
        start = window.get("start")
        end = window.get("end")
        numeric_value = window.get("value")
        if not isinstance(start, int) or isinstance(start, bool) or start < 0:
            raise ValueError(f"{object_name} {field_name} start must be non-negative")
        if not isinstance(end, int) or isinstance(end, bool) or end <= start:
            raise ValueError(f"{object_name} {field_name} end must be after start")
        if not _is_number(numeric_value) or numeric_value < 0:
            raise ValueError(f"{object_name} {field_name} value must be non-negative")
        if object_name == "machine" and numeric_value <= 0:
            raise ValueError(f"{object_name} {field_name} value must be positive")

        windows.append(
            {
                "start": start,
                "end": end,
                "value": numeric_value,
            }
        )
    return tuple(windows)


def _optional_positive_number_map(data, field_name):
    if field_name not in data:
        return {}

    value = data[field_name]
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be an object")

    costs = {}
    for cost_name, cost_value in value.items():
        if not isinstance(cost_name, str) or not cost_name.strip():
            raise ValueError("improvement cost name must be a non-empty string")
        if not _is_number(cost_value) or cost_value <= 0:
            raise ValueError(f"improvement cost {cost_name} must be positive")
        costs[cost_name.strip()] = cost_value
    return costs


def _optional_non_negative_number_map(data, field_name):
    if field_name not in data:
        return {}

    value = data[field_name]
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be an object")

    values = {}
    for value_name, numeric_value in value.items():
        if not isinstance(value_name, str) or not value_name.strip():
            raise ValueError("improvement value name must be a non-empty string")
        if not _is_number(numeric_value) or numeric_value < 0:
            raise ValueError(f"improvement value {value_name} must be non-negative")
        values[value_name.strip()] = numeric_value
    return values


def _is_number(value):
    return type(value) in (int, float) and abs(value) <= 10**9
