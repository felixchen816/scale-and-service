import csv
import json
from pathlib import Path

from factory_twin.export import (
    write_metrics_to_json,
    write_rows_to_csv,
    write_time_series_to_csv,
)


def test_write_rows_to_csv_creates_file(tmp_path):
    output_path = tmp_path / "results.csv"
    rows = [
        {
            "scenario": "balanced line",
            "machine": "standard cutter",
            "line_status": "stable",
        },
        {
            "scenario": "overloaded line",
            "machine": "slow press",
            "line_status": "overloaded",
        },
    ]

    write_rows_to_csv(rows, output_path)

    assert output_path.exists()


def test_write_rows_to_csv_writes_header_and_rows(tmp_path):
    output_path = tmp_path / "results.csv"
    rows = [
        {
            "scenario": "balanced line",
            "machine": "standard cutter",
            "line_status": "stable",
        },
        {
            "scenario": "overloaded line",
            "machine": "slow press",
            "line_status": "overloaded",
        },
    ]

    write_rows_to_csv(rows, output_path)

    with open(output_path, newline="") as csvfile:
        reader = csv.DictReader(csvfile)
        written_rows = list(reader)

    assert reader.fieldnames == ["scenario", "machine", "line_status"]
    assert written_rows[0]["scenario"] == "balanced line"
    assert written_rows[1]["line_status"] == "overloaded"


def test_write_metrics_to_json(tmp_path: Path):
    sample_metrics = {
        "line": "three-stage line",
        "completed": 19,
        "arrivals": 60,
        "throughput_per_hour": 19.0,
        "bottleneck_machine": "press",
        "line_capacity_per_hour": 20.0,
        "final_queue_lengths": {"cutter": 0, "press": 41, "inspector": 0},
        "max_queue_lengths": {"cutter": 0, "press": 41, "inspector": 1},
        "total_wip": 41,
        "queue_bottleneck": "press",
        "recommendation": (
            "Improve press capacity, reduce press process time, "
            "add parallel press capacity, or reduce arrivals."
        ),
    }

    json_file = tmp_path / "multi_stage_results.json"
    write_metrics_to_json(sample_metrics, json_file)

    assert json_file.exists()

    with open(json_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert data["line"] == "three-stage line"
    assert data["completed"] == 19
    assert data["queue_bottleneck"] == "press"
    assert data["final_queue_lengths"]["press"] == 41


def test_write_time_series_to_csv_combines_queue_and_completed_history(tmp_path):
    queue_history = [
        {"minute": 0, "cutter": 0, "press": 1},
        {"minute": 1, "cutter": 0, "press": 2},
    ]
    completed_history = [
        {"minute": 0, "completed": 0},
        {"minute": 1, "completed": 1},
    ]
    output_path = tmp_path / "history.csv"

    write_time_series_to_csv(queue_history, completed_history, output_path)

    with open(output_path, newline="") as csvfile:
        reader = csv.DictReader(csvfile)
        rows = list(reader)

    assert reader.fieldnames == ["minute", "cutter", "press", "completed"]
    assert rows[1]["press"] == "2"
    assert rows[1]["completed"] == "1"


def test_csv_sanitizes_text_and_keeps_numeric_cells(tmp_path):
    path = tmp_path / "cells.csv"
    write_rows_to_csv([{"=header": "  @command", "a": -22}], path)
    with path.open(newline="") as f:
        assert list(csv.reader(f)) == [["'=header", "a"], ["'  @command", "-22"]]


def test_csv_separates_released_units_rate_and_busy_units(tmp_path):
    path = tmp_path / "history.csv"
    write_time_series_to_csv(
        [{"minute": 1, "press": 2}],
        [{"minute": 1, "completed": 1}],
        path,
        [{"minute": 1, "arrivals": 1.5, "cumulative_arrivals": 4, "released": 2}],
        [{"minute": 1, "press": 1}],
    )
    with path.open(newline="") as f:
        row = next(csv.DictReader(f))
    assert row["arrivals"] == "1.5"
    assert row["released"] == "2"
    assert row["in_service:press"] == "1"
    assert row["press"] == "2"
