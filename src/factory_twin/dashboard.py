"""Static dashboard generation for factory scenario results."""

from html import escape
from pathlib import Path

from factory_twin import APP_NAME
from factory_twin.chart import (
    build_completed_trend_svg,
    build_queue_trend_svg,
    build_stage_queue_svgs,
    build_total_wip_svg,
)
from factory_twin.improvement_plan import describe_trial


def build_dashboard_html(rows, best):
    """Build a self-contained HTML dashboard for multi-stage scenarios."""
    scenario_rows = list(rows)
    best_name = best["scenario"] if best else "None"
    total_scenarios = len(scenario_rows)
    best_completed = best.get("completed", 0) if best else 0
    best_wip = best.get("total_wip", 0) if best else 0

    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>Factory simulation · {escape(APP_NAME)}</title>",
            f"<style>{_styles()}</style>",
            "</head>",
            "<body>",
            '<main class="shell">',
            '<section class="header">',
            "<div>",
            "<p>Factory Simulation Dashboard</p>",
            f"<h1>{escape(APP_NAME)}</h1>",
            "<span>Scenario comparison, bottleneck diagnosis, and improvement planning.</span>",
            "</div>",
            f'<strong class="status">Best Scenario (matched): {escape(best_name)}</strong>',
            "</section>",
            '<section class="metrics">',
            _metric("Scenarios", total_scenarios),
            _metric("Best Completed", best_completed),
            _metric("Best Total WIP", _format_number(best_wip)),
            _metric(
                "Best Completion Rate",
                _format_percent(best.get("completion_rate", 0) if best else 0),
            ),
            "</section>",
            '<section class="decision-band">',
            "<h2>Decision Snapshot</h2>",
            _decision_snapshot(best),
            "</section>",
            '<section class="panel">',
            "<h2>Executive Summary</h2>",
            _executive_summary(scenario_rows, best),
            "</section>",
            '<section class="two-column">',
            '<section class="panel">',
            "<h2>Model Assumptions</h2>",
            _assumptions_list(),
            _calibration(scenario_rows),
            "</section>",
            '<section class="panel">',
            "<h2>Limitations</h2>",
            _limitations_list(),
            "</section>",
            "</section>",
            '<section class="panel">',
            "<h2>Scenario Comparison</h2>",
            (
                "<p>Only the baseline and matched capacity changes compete on completed units. "
                "Ties favor lower total WIP and then a smaller peak queue.</p>"
            ),
            '<div class="table-wrap" role="region" aria-label="Scenario comparison" tabindex="0">',
            _comparison_table(scenario_rows, best_name),
            "</div>",
            "</section>",
            '<section class="panel">',
            "<h2>Recommended Improvements</h2>",
            (
                "<p>Each row tests changes against that row’s own demand, horizon, outages and scheduled durations. "
                "Costs and values use abstract score points. Freight is excluded.</p>"
            ),
            '<div class="table-wrap" role="region" aria-label="Improvement comparison" tabindex="0">',
            _improvement_table(scenario_rows),
            "</div>",
            *[_audit(row) for row in scenario_rows],
            "</section>",
            '<section class="chart-grid">',
            _dashboard_chart(
                "Best Scenario Total WIP",
                build_total_wip_svg(
                    best.get("queue_history", []) if best else [],
                    520,
                    260,
                    best.get("in_service_history") if best else None,
                ),
            ),
            _dashboard_chart(
                "Best Scenario Throughput",
                build_completed_trend_svg(
                    best.get("completed_history", []) if best else [],
                    520,
                    260,
                ),
            ),
            "</section>",
            '<section class="chart-grid">',
            *_chart_panels(scenario_rows),
            "</section>",
            '<section class="panel">',
            "<h2>Per-Stage Queue Charts</h2>",
            _stage_queue_charts(best),
            "</section>",
            "</main>",
            "</body>",
            "</html>",
        ]
    )


def write_dashboard_html(rows, best, output_path):
    """Write a self-contained HTML dashboard to disk."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_dashboard_html(rows, best), encoding="utf-8")


def _comparison_table(rows, best_name):
    body = []
    for row in rows:
        best_class = ' class="row-best"' if row["scenario"] == best_name else ""
        body.append(
            f"<tr{best_class}>"
            f"<td>{escape(row['scenario'])}</td>"
            f"<td>{escape(row.get('comparison_reason', ''))}</td>"
            f"<td>{row.get('arrivals', 0)}</td>"
            f"<td>{row['completed']}</td>"
            f"<td>{_format_percent(row['completion_rate'])}</td>"
            f"<td>{_format_number(row['throughput_per_hour'])}</td>"
            f"<td>{_format_number(row['total_wip'])}</td>"
            f"<td>{sum(row.get('in_service', {}).values())}</td>"
            f"<td>{escape(row['queue_bottleneck'])}</td>"
            f"<td>{row.get('largest_final_queue', 0)}</td>"
            f"<td>{row.get('largest_max_queue', 0)}</td>"
            f"<td>{_format_number(row.get('line_capacity_per_hour', 0))}</td>"
            "</tr>"
        )
    return (
        '<table class="comparison">'
        "<thead><tr><th>Scenario</th><th>Comparison</th><th>Released</th><th>Completed</th><th>Completion</th>"
        "<th>Throughput/hr</th><th>Total WIP</th><th>In service</th><th>Largest final queue</th>"
        "<th>Final size</th><th>Peak size (all stages)</th><th>Nominal capacity/hr</th></tr></thead>"
        f"<tbody>{''.join(body)}</tbody>"
        "</table>"
    )


def _calibration(rows):
    for row in rows:
        if row.get("calibration"):
            return (
                f"<p>{escape(row['calibration'])} "
                f'<a href="{escape(row["source"])}">Tesla quarterly update</a></p>'
            )
    return ""


def _audit(row):
    changes = row.get("improvement_options", []) + row.get("demand_experiments", [])
    items = [
        describe_trial(option) + (" Unranked demand experiment." if not option["matched"] else "")
        for option in changes
        if "input_diff" in option
    ]
    if not items:
        return ""
    return (
        f"<details><summary>{escape(row['scenario'])} · inputs and results</summary>"
        f"{_bullet_list(items)}</details>"
    )


def _improvement_table(rows):
    body = []
    for row in rows:
        best_improvement = row.get("best_improvement") or {}
        body.append(
            "<tr>"
            f"<td>{escape(row['scenario'])}</td>"
            f"<td>{escape(best_improvement.get('summary', 'No tested output gain.'))}</td>"
            f"<td>{best_improvement.get('completed_gain', 0)}</td>"
            f"<td>{_format_number(best_improvement.get('benefit_per_cost', 0))}</td>"
            f"<td>{_format_number(best_improvement.get('net_value', 0))}</td>"
            f"<td>{escape(row.get('matching_scenario') or 'None')}</td>"
            "</tr>"
        )
    return (
        "<table>"
        "<thead><tr><th>Scenario</th><th>Best Improvement</th><th>Gain</th>"
        "<th>Benefit/Cost</th><th>Net Value</th><th>Matching Scenario</th></tr></thead>"
        f"<tbody>{''.join(body)}</tbody>"
        "</table>"
    )


def _chart_panels(rows):
    panels = []
    for row in rows:
        stage = row.get("chart_station", row["queue_bottleneck"])
        svg = build_queue_trend_svg(row.get("queue_history", []), stage)
        panels.append(
            '<section class="chart-panel">'
            f"<h2>{escape(row['scenario'])}</h2>"
            f"<p>{escape(stage)} queue trend</p>"
            f"{svg}"
            "</section>"
        )
    return panels


def _executive_summary(rows, best):
    if not best:
        return "<p>No scenario data available.</p>"

    best_improvement = best.get("best_improvement") or {}
    action = "No tested intervention increased output."
    if best_improvement:
        action = (
            f"{escape(best_improvement['summary'])} "
            f"The matched trial added {best_improvement['completed_gain']} simulated completions."
        )
    excluded = sum(not row.get("matched", True) for row in rows)
    return (
        "<p>"
        f"The selected matched scenario is <strong>{escape(best['scenario'])}</strong>, "
        f"with {_format_percent(best['completion_rate'])} completion, "
        f"{_format_number(best['throughput_per_hour'])} parts/hour, and "
        f"{_format_number(best['total_wip'])} total WIP. "
        f"{action} Exploratory scenarios excluded from selection · {excluded}."
        "</p>"
    )


def _decision_snapshot(best):
    if not best:
        return "<p>No scenario data available.</p>"

    best_improvement = best.get("best_improvement") or {}
    items = [
        ("Selected scenario", best["scenario"]),
        ("Primary bottleneck (nominal)", best.get("bottleneck_machine", best["queue_bottleneck"])),
        ("Recommended action", best_improvement.get("summary", "No tested output gain.")),
        ("Completion rate", _format_percent(best["completion_rate"])),
    ]
    return "".join(_decision_item(label, value) for label, value in items)


def _decision_item(label, value):
    return (
        '<div class="decision-item">'
        f"<span>{escape(str(label))}</span>"
        f"<strong>{escape(str(value))}</strong>"
        "</div>"
    )


def _assumptions_list():
    assumptions = [
        "Arrivals use a fixed average rate unless a schedule overrides it. Only whole jobs enter.",
        "FIFO 2.0 counts waiting and in-service units in WIP. Queue charts count waiting only.",
        "Each machine processes one part at a time unless parallel units are configured.",
        "Queues are tracked in front of each stage and parts move in route order.",
        "Downtime minutes represent planned unavailable time for a machine.",
    ]
    return _bullet_list(assumptions)


def _limitations_list():
    limitations = [
        "The model is deterministic, so it does not yet sample random arrivals or failures.",
        "A queue is an observation. A matched trial measures the effect of a specific change.",
        "Buffers are unlimited. Scheduled durations override base speed, including on faster equipment.",
        "Recommendations identify operational levers but do not schedule implementation work.",
    ]
    return _bullet_list(limitations)


def _bullet_list(items):
    return "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>"


def _dashboard_chart(title, svg):
    return f'<section class="chart-panel"><h2>{escape(title)}</h2>{svg}</section>'


def _stage_queue_charts(best):
    if not best:
        return "<p>No scenario data available.</p>"

    charts = build_stage_queue_svgs(best.get("queue_history", []))
    if not charts:
        return "<p>No queue history available.</p>"

    return "".join(
        f'<section class="stage-chart"><h3>{escape(stage)}</h3>{svg}</section>'
        for stage, svg in charts.items()
    )


def _metric(label, value):
    return (
        '<div class="metric">'
        f"<span>{escape(str(label))}</span>"
        f"<strong>{escape(str(value))}</strong>"
        "</div>"
    )


def _format_number(value):
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def _format_percent(value):
    return f"{value * 100:.1f}%"


def _styles():
    return """
* { box-sizing: border-box; }
body {
  margin: 0;
  line-height: 1.4;
  color: #172026;
  background: #eef3f4;
  font-family: Arial, Helvetica, sans-serif;
}
.shell {
  width: min(1180px, calc(100% - 32px));
  margin: 0 auto;
  padding: 28px 0 40px;
}
.header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  padding: 24px;
  border: 1px solid #cad7da;
  border-left: 6px solid #1f6f78;
  border-radius: 8px;
  background: #ffffff;
}
.header p {
  margin: 0 0 8px;
  color: #6b7280;
  font-size: 14px;
  text-transform: uppercase;
}
.header span {
  display: block;
  margin-top: 10px;
  color: #52616b;
  line-height: 1.5;
}
h1 {
  margin: 0;
  font-size: 36px;
  line-height: 1.1;
}
h2 {
  margin: 0 0 16px;
  font-size: 20px;
}
.status {
  padding: 10px 12px;
  border: 1px solid #1f6f78;
  border-radius: 8px;
  color: #1f6f78;
  background: #edf8f9;
  overflow-wrap: anywhere;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0;
}
.metric,
.panel,
.chart-panel,
.decision-band {
  border: 1px solid #d7dee2;
  border-radius: 8px;
  background: #ffffff;
  box-shadow: 0 8px 24px rgba(32, 49, 57, 0.06);
}
.metric {
  padding: 16px;
}
.metric span {
  display: block;
  color: #667085;
  font-size: 13px;
}
.metric strong {
  display: block;
  margin-top: 8px;
  font-size: 24px;
}
.decision-band {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  padding: 18px;
  margin-bottom: 16px;
}
.decision-band h2 {
  grid-column: 1 / -1;
  margin-bottom: 4px;
}
.decision-item {
  min-height: 96px;
  padding: 14px;
  border: 1px solid #d9e3e6;
  border-radius: 8px;
  background: #f8fbfb;
}
.decision-item span {
  display: block;
  color: #667085;
  font-size: 13px;
}
.decision-item strong {
  display: block;
  margin-top: 8px;
  color: #172026;
  line-height: 1.35;
}
.panel {
  margin-top: 16px;
  padding: 18px;
  overflow-x: auto;
}
.two-column {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-top: 16px;
}
.two-column .panel {
  margin-top: 0;
}
ul {
  margin: 0;
  padding-left: 20px;
}
li {
  margin: 8px 0;
}
details { margin-top: 16px; }
.table-wrap { overflow-x: auto; }
:focus-visible { outline: 3px solid #155e66; outline-offset: 3px; }
table.comparison { min-width: 1120px; }
td:first-child, th:first-child { position: sticky; left: 0; min-width: 96px; max-width: 140px; }
td:first-child { background: white; }
td:nth-child(2) { min-width: 180px; }
.comparison td:nth-child(9) { min-width: 95px; }

summary { cursor: pointer; font-weight: bold; color: #155e66; }
td, .metric, .decision-item, h2, details { overflow-wrap: anywhere; }
table {
  font-variant-numeric: tabular-nums;
  min-width: 900px;
  width: 100%;
  border-collapse: collapse;
}
th,
td {
  padding: 10px 8px;
  border-bottom: 1px solid #e5e7eb;
  text-align: left;
  vertical-align: top;
}
th {
  color: #45515c;
  background: #f5f8f8;
  font-size: 13px;
}
td:nth-child(n+3), th:nth-child(n+3) { text-align: right; }
tr.row-best td {
  background: #f0f8f5;
  border-bottom-color: #b9d8c8;
}
tr.row-best td:first-child {
  border-left: 4px solid #2e7d56;
  font-weight: 700;
}
.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-top: 16px;
}
.chart-panel {
  padding: 18px;
}
.chart-panel p {
  margin: -8px 0 12px;
  color: #667085;
}
.chart-panel svg {
  width: 100%;
  height: auto;
}
.stage-chart {
  margin-top: 16px;
}
.stage-chart h3 {
  margin: 0 0 8px;
  font-size: 16px;
}
.stage-chart svg {
  width: 100%;
  height: auto;
}
@media (max-width: 820px) {
  .header {
    align-items: flex-start;
    flex-direction: column;
  }
  .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chart-grid,
  .two-column,
  .decision-band {
    grid-template-columns: 1fr;
  }
  .decision-band h2 {
    grid-column: auto;
  }
  h1 {
    font-size: 28px;
  }
}
"""
