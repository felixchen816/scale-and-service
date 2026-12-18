"""Regression cases for comparing interventions against a constant workload."""

from dataclasses import replace
from pathlib import Path

import pytest

from factory_twin import improvement_plan
from factory_twin.config import load_multi_stage_scenarios
from factory_twin.improvement_plan import (
    build_improvement_options,
    choose_best_improvement,
)
from factory_twin.line import ProductionLine
from factory_twin.machine import Machine
from factory_twin.multi_stage import simulate_production_line
from factory_twin.multi_stage_comparison import (
    MultiStageScenario,
    compare_multi_stage_scenarios,
)
from factory_twin.multi_stage_decision import choose_best_multi_stage_scenario


@pytest.fixture
def surge():
    return MultiStageScenario(
        name="surge",
        minutes=32,
        arrival_rate=0,
        arrival_schedule=({"start": 2, "end": 18, "value": 2},),
        line=ProductionLine(
            "surge",
            [
                Machine(
                    "cut",
                    1,
                    parallel_units=2,
                    downtime_minutes=(6,),
                    process_time_schedule=({"start": 8, "end": 11, "value": 1.5},),
                ),
                Machine(
                    "press",
                    3,
                    downtime_minutes=(10, 11),
                    process_time_schedule=({"start": 12, "end": 20, "value": 6},),
                ),
            ],
        ),
    )


def test_option_runs_preserve_workload_and_operating_conditions(surge, monkeypatch):
    calls = []

    def spy(line, minutes, arrival_rate, arrival_schedule=()):
        calls.append((line.machines, minutes, arrival_rate, arrival_schedule))
        return simulate_production_line(line, minutes, arrival_rate, arrival_schedule)

    monkeypatch.setattr(improvement_plan, "simulate_production_line", spy)
    compare_multi_stage_scenarios([surge])
    cut, press = surge.line.machines
    for target in (replace(press, process_time=2), replace(press, parallel_units=2)):
        assert ([cut, target], 32, 0, surge.arrival_schedule) in calls


def test_option_simulations_match_independent_reruns(surge):
    row = compare_multi_stage_scenarios([surge])[0]
    cut, press = surge.line.machines
    for label, field, before, after in (
        ("reduce process time", "process_time", 3, 2),
        ("add parallel capacity", "parallel_units", 1, 2),
    ):
        changed = replace(press, **{field: after})
        expected = simulate_production_line(
            ProductionLine("surge", [cut, changed]), 32, 0, surge.arrival_schedule
        )
        actual = next(o for o in row["improvement_options"] if o["option"] == label)
        assert actual["after_completed"] == expected["completed"]
        assert actual["before_wip"] == row["arrivals"] - row["completed"]
        assert actual["after_wip"] == expected["total_wip"]
        assert actual["input_diff"] == {f"machines.1.{field}": {"before": before, "after": after}}
        assert actual["before_arrivals"] == actual["after_arrivals"] == 32


def test_no_change_replay_including_scheduled_inputs(surge):
    first = simulate_production_line(surge.line, 32, 0, surge.arrival_schedule)
    options = build_improvement_options(surge.line, first)
    projected = next(o for o in options if o["option"] == "add parallel capacity")
    assert projected["after_arrivals"] == 32
    assert simulate_production_line(surge.line, 32, 0, surge.arrival_schedule) == first
    assert compare_multi_stage_scenarios([surge]) == compare_multi_stage_scenarios([surge])


def test_experiments_cannot_win_or_match_by_numeric_coincidence():
    path = Path(__file__).resolve().parents[1] / "examples" / "multi_stage_scenarios.json"
    rows = compare_multi_stage_scenarios(load_multi_stage_scenarios(path))
    assert choose_best_multi_stage_scenario(rows)["scenario"] == "baseline"
    assert rows[0]["matching_scenario"] is None
    assert all(not row["matched"] for row in rows[1:])
    assert "downtime" in rows[1]["comparison_reason"]
    assert "arrival_rate" in rows[3]["comparison_reason"]
    parallel = next(
        o for o in rows[0]["improvement_options"] if o["option"] == "add parallel capacity"
    )
    assert parallel["before_bottleneck"] == "press"
    assert parallel["after_bottleneck"] == "inspector"


def test_reducing_arrivals_is_never_an_improvement(surge):
    metrics = simulate_production_line(surge.line, 32, 0, surge.arrival_schedule)
    options = build_improvement_options(surge.line, metrics, 32, 0)
    experiment = next(o for o in options if o["option"] == "reduce arrivals")
    assert experiment["completed_gain"] is None
    assert experiment["benefit_per_cost"] is None
    assert choose_best_improvement([experiment]) is None
    assert choose_best_improvement([{"completed_gain": 0, "benefit_per_cost": 0}]) is None


def test_html_and_markdown_show_scope_and_trials():
    from factory_twin.dashboard import build_dashboard_html
    from factory_twin.multi_stage_report import build_multi_stage_report

    path = Path(__file__).resolve().parents[1] / "examples" / "multi_stage_scenarios.json"
    rows = compare_multi_stage_scenarios(load_multi_stage_scenarios(path))
    best = choose_best_multi_stage_scenario(rows)
    for output in (build_dashboard_html(rows, best), build_multi_stage_report(rows, best)):
        assert "score points" in output
        assert "Experiment only" in output
        assert "machines.1.parallel_units 1 → 2" in output
        assert "Nominal bottleneck press → inspector" in output
        assert "Unranked demand experiment" in output


def test_parallel_limit_does_not_break_other_options():
    scenario = MultiStageScenario(
        "many", ProductionLine([Machine("press", 3, 128)]), minutes=1, arrival_rate=130
    )
    row = compare_multi_stage_scenarios([scenario])[0]
    assert [o["option"] for o in row["improvement_options"]] == ["reduce process time"]
    assert row["best_improvement"] is None


def test_mismatched_demand_and_horizon_cannot_silently_change(surge):
    metrics = simulate_production_line(surge.line, 32, 0, surge.arrival_schedule)
    for field in ({"arrival_schedule": ()}, {"arrival_rate": 1}, {"minutes": 33}):
        with pytest.raises(ValueError, match="must match the baseline"):
            build_improvement_options(surge.line, metrics, **field)


def test_matching_requires_same_arrival_timing_even_if_releases_match(surge):
    cut, press = surge.line.machines
    candidate = replace(
        surge,
        name="faster press",
        line=ProductionLine([cut, replace(press, process_time=2)]),
    )
    shifted = replace(
        candidate,
        name="earlier orders",
        arrival_schedule=({"start": 0, "end": 16, "value": 2},),
    )
    rows = compare_multi_stage_scenarios([surge, candidate, shifted])
    assert [row["matched"] for row in rows] == [True, True, False]
    assert all(row["arrivals"] == 32 for row in rows)
    assert choose_best_multi_stage_scenario(rows)["scenario"] == "faster press"
