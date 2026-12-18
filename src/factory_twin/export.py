"""Export tools for production line simulation data and metrics."""

import csv
import json
from pathlib import Path


def write_rows_to_csv(rows, output_path):
    """Write comparison rows to a CSV file."""
    if not rows:
        return

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = rows[0].keys()

    def safe(cell):
        if isinstance(cell, str) and cell.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + cell
        return cell

    with open(output_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([safe(key) for key in fieldnames])
        writer.writerows([safe(row.get(key)) for key in fieldnames] for row in rows)


def write_metrics_to_json(metrics, output_path):
    """Write multi-stage simulation metrics dictionary to a formatted JSON file."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as json_file:
        json.dump(metrics, json_file, indent=4, allow_nan=False)


def write_time_series_to_csv(queue_history, completed_history, output_path, arrival_history=None, in_service_history=None):
    """Write queue and completed histories to a single CSV file."""
    if not queue_history:
        return

    completed_by_minute = {
        row["minute"]: row["completed"]
        for row in completed_history
    }
    arrivals_by_minute = {
        row["minute"]: row
        for row in (arrival_history or [])
    }
    service_by_minute = {
        row["minute"]: row for row in (in_service_history or [])
    }
    rows = []
    for queue_row in queue_history:
        row = dict(queue_row)
        row["completed"] = completed_by_minute.get(row["minute"], 0)
        arrival_row = arrivals_by_minute.get(row["minute"], {})
        if arrival_row:
            row["arrivals"] = arrival_row.get("arrivals", 0)
            row["cumulative_arrivals"] = arrival_row.get("cumulative_arrivals", 0)
            if "released" in arrival_row:
                row["released"] = arrival_row["released"]
        for key, count in service_by_minute.get(row["minute"], {}).items():
            if key != "minute":
                row[f"in_service:{key}"] = count
        rows.append(row)

    write_rows_to_csv(rows, output_path)
