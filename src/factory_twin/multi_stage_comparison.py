"""Factory-only comparisons against a declared or first baseline."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from factory_twin.improvement_plan import (
    build_improvement_options,
    choose_best_improvement,
    input_diff,
    operating_inputs,
    rank_improvement_options,
)
from factory_twin.line import ProductionLine
from factory_twin.line_analysis import explain_queue_bottleneck, find_queue_bottleneck
from factory_twin.multi_stage import simulate_production_line


@dataclass
class MultiStageScenario:
    """Configuration for a multi-stage line simulation scenario."""

    name: str
    line: ProductionLine
    minutes: int = 60
    arrival_rate: float = 1.0
    arrival_schedule: tuple = ()
    improvement_costs: dict = field(default_factory=dict)
    improvement_values: dict = field(default_factory=dict)


FREMONT_SOURCE = (
    "https://ir.tesla.com/_flysystem/s3/sec/000162828025002993/tsla-20250129-gen.pdf#page=11"
)
FREMONT_NOTE = (
    "Calibration to a published capacity assumption. Tesla’s Q4 2024 update "
    "(29 January 2025) lists California Model 3/Y installed capacity above "
    "550,000 vehicles per year. The example uses 550,000 to set demand. "
    "Station timings and disruptions are synthetic. No internal operating data "
    "or independent predictive validation is involved."
)


def _inputs(scenario):
    return operating_inputs(
        scenario.line, scenario.minutes, scenario.arrival_rate, scenario.arrival_schedule
    )


def _comparison(diff):
    if not diff:
        return True, "Baseline inputs"
    if len(diff) == 1:
        field, change = next(iter(diff.items()))
        if (
            field.endswith(".process_time")
            and change["after"] < change["before"]
            or field.endswith(".parallel_units")
            and change["after"] > change["before"]
        ):
            return True, f"Matched intervention on {field}"
    return False, "Experiment only. Changed " + ", ".join(diff)


def compare_multi_stage_scenarios(scenarios: Sequence[MultiStageScenario]):
    """Every scenario has its own local trials. Only matched rows compete overall."""
    if not scenarios:
        return []
    baseline = next((s for s in scenarios if s.name.lower() == "baseline"), scenarios[0])
    reference = _inputs(baseline)
    rows = []
    for scenario in scenarios:
        inputs = _inputs(scenario)
        diff = input_diff(reference, inputs)
        matched, reason = _comparison(diff)
        metrics = simulate_production_line(
            scenario.line, scenario.minutes, scenario.arrival_rate, scenario.arrival_schedule
        )
        final_queues = metrics["final_queue_lengths"]
        options = build_improvement_options(
            scenario.line,
            metrics,
            scenario.minutes,
            scenario.arrival_rate,
            scenario.improvement_costs,
            scenario.improvement_values,
            scenario.arrival_schedule,
        )
        ranked = rank_improvement_options(options)
        best = choose_best_improvement(ranked)
        completed = metrics["completed"]
        arrivals = metrics["arrivals"]
        queue_station = find_queue_bottleneck(final_queues)
        chart_station = (
            queue_station
            if queue_station != "none"
            else max(metrics["max_queue_lengths"], key=metrics["max_queue_lengths"].get)
        )
        row = {
            **metrics,
            "scenario": scenario.name,
            "inputs": inputs,
            "matched": matched,
            "comparison_reason": reason,
            "baseline": baseline.name,
            "input_diff": diff,
            "queue_bottleneck": queue_station,
            "chart_station": chart_station,
            "largest_final_queue": max(final_queues.values(), default=0),
            "largest_max_queue": max(metrics["max_queue_lengths"].values(), default=0),
            "wip_per_completed_part": metrics["total_wip"] / completed if completed else 0,
            "completion_rate": completed / arrivals if arrivals else 0,
            "explanation": explain_queue_bottleneck(final_queues),
            "recommendation": best["summary"]
            if best
            else "No tested intervention increased output.",
            "improvement_options": ranked,
            "demand_experiments": [o for o in options if not o["matched"]],
            "best_improvement": best,
            "matching_scenario": None,
        }
        if scenario.name.lower().startswith("tesla fremont "):
            row.update(calibration=FREMONT_NOTE, source=FREMONT_SOURCE)
        rows.append(row)

    for row in rows:
        best = row["best_improvement"]
        if best:
            for candidate in rows:
                if input_diff(row["inputs"], candidate["inputs"]) == best["input_diff"]:
                    row["matching_scenario"] = candidate["scenario"]
                    break
    return rows
