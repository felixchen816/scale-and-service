import json

from examples.run_simple_line import main


def test_example_accepts_config_and_output_paths(tmp_path):
    config_path = tmp_path / "scenarios.json"
    config_path.write_text(
        json.dumps(
            [
                {
                    "name": "custom baseline",
                    "minutes": 60,
                    "arrival_rate": 1.0,
                    "machines": [
                        {"name": "cutter", "process_time": 1},
                        {"name": "press", "process_time": 3},
                        {"name": "inspector", "process_time": 2},
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    multi_stage_json = tmp_path / "multi_stage_results.json"
    multi_stage_report = tmp_path / "multi_stage_report.md"
    multi_stage_history_csv = tmp_path / "multi_stage_history.csv"
    multi_stage_chart_svg = tmp_path / "multi_stage_queue_chart.svg"
    dashboard_html = tmp_path / "dashboard.html"
    simple_csv = tmp_path / "simple_line_results.csv"
    simple_report = tmp_path / "simple_line_report.md"

    main(
        [
            "--multi-stage-config",
            str(config_path),
            "--multi-stage-json",
            str(multi_stage_json),
            "--multi-stage-report",
            str(multi_stage_report),
            "--multi-stage-history-csv",
            str(multi_stage_history_csv),
            "--multi-stage-chart-svg",
            str(multi_stage_chart_svg),
            "--dashboard-html",
            str(dashboard_html),
            "--simple-csv",
            str(simple_csv),
            "--simple-report",
            str(simple_report),
        ]
    )

    assert multi_stage_json.exists()
    assert multi_stage_report.exists()
    assert multi_stage_history_csv.exists()
    assert multi_stage_chart_svg.exists()
    assert dashboard_html.exists()
    assert simple_csv.exists()
    assert simple_report.exists()
    assert "custom baseline" in multi_stage_report.read_text(encoding="utf-8")

    exported_metrics = json.loads(multi_stage_json.read_text(encoding="utf-8"))
    assert exported_metrics["scenario"] == "custom baseline"
    assert exported_metrics["best_improvement"]["target"] == "press"
    assert exported_metrics["best_improvement"]["completed_gain"] > 0
    assert len(exported_metrics["queue_history"]) == 60
    assert exported_metrics["completed_history"][-1]["completed"] == exported_metrics["completed"]
    assert exported_metrics["downtime_events"] == {
        "cutter": 0,
        "press": 0,
        "inspector": 0,
    }
    assert "completed" in multi_stage_history_csv.read_text(encoding="utf-8")
    assert "<svg" in multi_stage_chart_svg.read_text(encoding="utf-8")
    assert "Scale &amp; Service" in dashboard_html.read_text(
        encoding="utf-8"
    )


def test_bad_input_preserves_exports_and_stops_before_simulation(tmp_path, monkeypatch):
    import pytest

    from examples import run_simple_line

    def unexpected_run(*args):
        pytest.fail("simulation started before validation")

    monkeypatch.setattr(run_simple_line, "compare_scenarios", unexpected_run)
    path = tmp_path / "input.json"
    path.write_text('[{"name":"test","minutes":900000,"machines":[{"name":"cut","process_time":1}]}]')
    previous = tmp_path / "multi_stage_results.json"
    previous.write_text("existing work")
    with pytest.raises(ValueError, match="minutes"):
        main(["--multi-stage-config", str(path), "--output-dir", str(tmp_path)])
    assert previous.read_text() == "existing work"
