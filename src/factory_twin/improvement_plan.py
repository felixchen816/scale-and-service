"""Factory-only interventions scored in abstract points, independent of freight."""

from dataclasses import asdict, replace
from fractions import Fraction
from json import dumps

from factory_twin.line import ProductionLine
from factory_twin.line_analysis import find_queue_bottleneck
from factory_twin.machine import exact
from factory_twin.multi_stage import simulate_production_line


def operating_inputs(line, minutes, arrival_rate, arrival_schedule):
    """Flat field paths make reproducing a change independent of scenario labels."""
    settings = {
        "minutes": minutes,
        "arrival_rate": arrival_rate,
        "arrival_schedule": tuple(arrival_schedule),
    }
    for i, machine in enumerate(line.machines):
        for field, value in asdict(machine).items():
            settings[f"machines.{i}.{field}"] = value
    return settings


def input_diff(before, after):
    return {
        key: {"before": before.get(key), "after": after.get(key)}
        for key in sorted(before.keys() | after.keys())
        if before.get(key) != after.get(key)
    }


def build_improvement_options(
    line,
    metrics,
    minutes=None,
    arrival_rate=None,
    option_costs=None,
    option_values=None,
    arrival_schedule=None,
):
    """Replay one change at a time. Recover omitted demand settings from the run."""
    option_costs = option_costs or {}
    option_values = option_values or {}
    if minutes is None:
        minutes = metrics.get("minutes", 60)
    if arrival_rate is None:
        arrival_rate = metrics.get("arrival_rate", 1.0)
    if arrival_schedule is None:
        arrival_schedule = metrics.get("arrival_schedule", ())
    arrival_schedule = tuple(arrival_schedule)

    final_queues = metrics.get("final_queue_lengths", {})
    if not any(final_queues.values()):
        return []

    target = find_queue_bottleneck(final_queues)
    machines = list(line.machines)
    index = next(i for i, machine in enumerate(machines) if machine.name == target)
    machine = machines[index]
    original = operating_inputs(line, minutes, arrival_rate, arrival_schedule)
    for field in ("minutes", "arrival_rate", "arrival_schedule"):
        baseline = metrics.get(field, original[field])
        if field == "arrival_schedule":
            baseline = tuple(baseline)
        if baseline != original[field]:
            raise ValueError(f"{field} must match the baseline")

    def evaluate(label, cost, summary, replacement=None, *, demand_experiment=False):
        changed = machines.copy()
        rate = arrival_rate
        schedule = arrival_schedule
        if demand_experiment:
            # Reduce both the default rate and each scheduled rate by 20%.
            def reduce_rate(value):
                return float(round(exact(value) * Fraction(4, 5), 18))

            rate = reduce_rate(rate)
            schedule = tuple({**w, "value": reduce_rate(w["value"])} for w in schedule)
        else:
            changed[index] = replacement

        trial = ProductionLine(line.name, changed)
        after = simulate_production_line(trial, minutes, rate, schedule)
        diff = input_diff(original, operating_inputs(trial, minutes, rate, schedule))
        if not demand_experiment and after["arrivals"] != metrics.get(
            "arrivals", after["arrivals"]
        ):
            raise ValueError("matched intervention changed released units")

        before_wip = metrics.get("total_wip", sum(final_queues.values()))
        gain = None if demand_experiment else after["completed"] - metrics["completed"]
        value = None if demand_experiment else gain * option_values.get("completed_part", 0)
        return {
            "option": label,
            "target": target,
            "matched": not demand_experiment,
            "input_diff": diff,
            "before_arrivals": metrics.get("arrivals"),
            "after_arrivals": after["arrivals"],
            "before_bottleneck": line.bottleneck_machine.name,
            "after_bottleneck": trial.bottleneck_machine.name,
            "before_queue_bottleneck": target,
            "after_queue_bottleneck": find_queue_bottleneck(after["final_queue_lengths"]),
            "before_completed": metrics["completed"],
            "after_completed": after["completed"],
            "completed_gain": gain,
            "before_wip": before_wip,
            "after_wip": after["total_wip"],
            "wip_reduction": None if demand_experiment else before_wip - after["total_wip"],
            "cost": cost,
            "cost_unit": "score points",
            "benefit_per_cost": None if demand_experiment else gain / cost,
            "estimated_value": value,
            "net_value": None if demand_experiment else value - cost,
            "summary": summary,
        }

    # Scheduled durations are absolute overrides. Only base service changes.
    duration = exact(machine.process_time)
    faster = float(round(max(duration - 1, Fraction(duration, 2)), 18))
    options = []
    if 0 < faster < duration:
        options.append(
            evaluate(
                "reduce process time",
                option_costs.get("reduce_process_time", 2),
                f"Improve {target} by reducing process time.",
                replace(machine, process_time=faster),
            )
        )
    if machine.parallel_units < 128:
        options.append(
            evaluate(
                "add parallel capacity",
                option_costs.get("add_parallel_capacity", 4),
                f"Improve {target} by adding parallel capacity.",
                replace(machine, parallel_units=machine.parallel_units + 1),
            )
        )
    options.append(
        evaluate(
            "reduce arrivals",
            option_costs.get("reduce_arrivals", 1),
            "Demand experiment only. Releases change, so productivity is unscored.",
            demand_experiment=True,
        )
    )
    return options


def describe_trial(option):
    """Common audit text for the static dashboard and Markdown report."""
    fields = [
        f"{field} {dumps(change['before'])} → {dumps(change['after'])}"
        for field, change in option["input_diff"].items()
    ]
    return (
        f"{option['option']}. {', '.join(fields)}. "
        f"Releases {option['before_arrivals']} → {option['after_arrivals']}. "
        f"Completed {option['before_completed']} → {option['after_completed']}. "
        f"Nominal bottleneck {option['before_bottleneck']} → {option['after_bottleneck']}. "
        f"Largest terminal queue {option['before_queue_bottleneck']} → {option['after_queue_bottleneck']}."
    )


def _score(option):
    return (option["benefit_per_cost"], option["completed_gain"], option.get("wip_reduction", 0))


def choose_best_improvement(options):
    """Recommend only interventions that increase output on the same demand."""
    candidates = (o for o in options if o.get("matched", True) and o["completed_gain"] > 0)
    return max(candidates, key=_score, default=None)


def rank_improvement_options(options):
    """Exclude demand experiments, retaining them separately in the comparison."""
    ranked = sorted((o for o in options if o.get("matched", True)), key=_score, reverse=True)
    return [{**option, "rank": i} for i, option in enumerate(ranked, 1)]
