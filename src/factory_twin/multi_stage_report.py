from factory_twin.chart import build_queue_trend_chart
from factory_twin.improvement_plan import describe_trial


def build_multi_stage_report(rows, best):
    """Build a Markdown report for multi-stage scenario comparisons."""
    lines = [
        "# Multi-Stage Production Line Report",
        "",
        "## Recommendation",
        "",
        f"Best scenario: {best['scenario']}",
        "",
        "## Case Study",
        "",
        _case_study(rows, best),
        "",
        (
            f"Model `{best.get('model_version', 'FIFO')}`. "
            "Total WIP includes waiting and in-service units. Peaks measure waiting across all stages. "
            "Nominal capacity excludes downtime and schedule effects. "
            "Improvement costs and values use abstract score points. Freight is excluded."
        ),
        *_calibration(rows),
        "",
        "## Scenario Results",
        "",
        "| Scenario | Completed | Arrivals | Completion Rate | Throughput/hr | Total WIP | Largest Final Queue | Largest Max Queue | WIP/Completed | Bottleneck Machine | Queue Bottleneck | Observation | Best Improvement | Completed Gain | Benefit/Cost | Matching Scenario |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | --- |",
    ]

    for row in rows:
        lines.append(
            f"| {row['scenario']} | {row['completed']} | {row['arrivals']} | "
            f"{_format_number(row['completion_rate'])} | "
            f"{_format_number(row['throughput_per_hour'])} | "
            f"{row['total_wip']} | {row['largest_final_queue']} | "
            f"{row['largest_max_queue']} | "
            f"{_format_number(row['wip_per_completed_part'])} | "
            f"{row['bottleneck_machine']} | {row['queue_bottleneck']} | "
            f"{row.get('explanation', row['recommendation'])} | "
            f"{_improvement_summary(row)} | {_improvement_gain(row)} | "
            f"{_format_number(_improvement_benefit_per_cost(row))} | "
            f"{_matching_scenario(row)} |"
        )

    lines.extend(
        [
            "",
            "## Ranked Improvement Options",
            "",
            "Each trial uses its own row as the baseline. Scheduled durations override base speed.",
            "",
            "| Scenario | Rank | Option | Target | Cost | Completed Gain | WIP Reduction | Benefit/Cost | Estimated Value | Net Value |",
            "| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in rows:
        improvement_options = row.get("improvement_options") or []
        if not improvement_options:
            lines.append(
                f"| {row['scenario']} | 0 | No trial available. |  | 0 | 0 | 0 | 0 | 0 | 0 |"
            )
            continue

        for option in improvement_options:
            lines.append(
                f"| {row['scenario']} | {option['rank']} | "
                f"{option['option']} | {option['target']} | "
                f"{option['cost']} | {option['completed_gain']} | "
                f"{option['wip_reduction']} | "
                f"{_format_number(option['benefit_per_cost'])} | "
                f"{_format_number(option.get('estimated_value', 0))} | "
                f"{_format_number(option.get('net_value', 0))} |"
            )

    lines.extend(["", "## Inputs and comparison scope", ""])
    for row in rows:
        lines.extend(
            [
                f"### {row['scenario']}",
                "",
                row.get("comparison_reason", "Baseline inputs"),
                "",
                (
                    f"Nominal capacity {_format_number(row.get('line_capacity_per_hour', 0))} units/hour. "
                    f"Units in service at the horizon · {sum(row.get('in_service', {}).values())}."
                ),
                "",
            ]
        )
        for option in row.get("improvement_options", []):
            if "input_diff" in option:
                lines.append(f"- {describe_trial(option)}")
        for option in row.get("demand_experiments", []):
            lines.append(f"- Unranked demand experiment. {describe_trial(option)}")
        lines.append("")
    lines.extend(
        [
            "",
            "## Queue Trend Charts",
            "",
        ]
    )
    for row in rows:
        stage = row.get("chart_station", row["queue_bottleneck"])
        lines.extend(
            [
                f"### {row['scenario']} - {stage}",
                "",
                "```text",
                build_queue_trend_chart(
                    row.get("queue_history", []),
                    stage,
                ),
                "```",
                "",
            ]
        )

    lines.append("")
    return "\n".join(lines)


def _calibration(rows):
    for row in rows:
        if row.get("calibration"):
            return ["", f"{row['calibration']} [Tesla quarterly update]({row['source']})"]
    return []


def _format_number(value):
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def _case_study(rows, best):
    baseline = _baseline_row(rows) or rows[0]
    statement = (
        f"Baseline completed {baseline['completed']} of {baseline['arrivals']} arrivals "
        f"with {_format_number(baseline['total_wip'])} total WIP. "
    )
    if best["scenario"] != baseline["scenario"]:
        change = best["completed"] - baseline["completed"]
        statement += (
            f"{best['scenario']} finished with a completed-part change of {change} and "
            f"a WIP change of {best['total_wip'] - baseline['total_wip']}. "
            f"{_bottleneck_change(baseline, best)} "
        )
    statement += (
        "Only matched inputs compete on completed units, then lower WIP and lower peak queue. "
        "A queue alone cannot establish the value of an intervention. "
    )
    trial = best.get("best_improvement")
    if not trial:
        return statement + "No tested intervention increased output."
    return (
        f"{statement}{trial['summary']} "
        f"The matched trial added {trial['completed_gain']} simulated completions."
    )


def _baseline_row(rows):
    for row in rows:
        if row["scenario"].lower() == "baseline":
            return row
    return None


def _bottleneck_change(baseline, best):
    if baseline["queue_bottleneck"] == best["queue_bottleneck"]:
        return f"The queue bottleneck remained {best['queue_bottleneck']}."
    return (
        f"The queue bottleneck moved from {baseline['queue_bottleneck']} "
        f"to {best['queue_bottleneck']}."
    )


def _improvement_summary(row):
    best_improvement = row.get("best_improvement")
    if not best_improvement:
        return "No tested output gain."
    return best_improvement["summary"]


def _improvement_gain(row):
    best_improvement = row.get("best_improvement")
    if not best_improvement:
        return 0
    return best_improvement["completed_gain"]


def _improvement_benefit_per_cost(row):
    best_improvement = row.get("best_improvement")
    if not best_improvement:
        return 0
    return best_improvement["benefit_per_cost"]


def _matching_scenario(row):
    return row.get("matching_scenario") or "None"
