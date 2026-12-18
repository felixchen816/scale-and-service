"""Offline checks for the pinned public extract and arbitrary normalized production rows."""

import csv
import hashlib
import json
from datetime import datetime, timedelta

import pytest

from factory_twin.production_history import MAX_ROWS, analyze
from scripts.prepare_production import FIELDS, FIXTURE, _normalize, prepare

AS_OF = "2023-02-11T00:00:00"
OBSERVATION = {
    "batch_id": "JOB-7",
    "sku": "A1",
    "station": "Cutter",
    "start": "2023-01-02T10:00:00",
    "end": "2023-01-02T11:00:00",
    "quantity": "60",
}


def test_published_extract_matches_known_source_row_and_checksum():
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == (
        "6df9a8883e99e4513e314eb7c02d84aae0107d62b28d7f3bfeba82d7429355a7"
    )
    row = _normalize(
        2, ["44764", "3", "2849", "8547", "0.49865482638888892", "0.86591107638888887"]
    )
    assert row == (
        "Z18146866-R2",
        "3L",
        "Bottling",
        "2022-07-22T11:58:04",
        "2022-07-22T20:46:55",
        2849,
    )
    with FIXTURE.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        assert tuple(next(reader)) == FIELDS
        assert next(reader) == list(map(str, row))


def test_unrecognized_source_bytes_are_never_parsed(tmp_path):
    file = tmp_path / "input.xlsx"
    file.write_bytes(b"not the pinned file")
    with pytest.raises(ValueError, match="SHA-256"):
        prepare(file)
    with pytest.raises(ValueError, match="volume"):
        _normalize(3, ["44764", "3", "10", "20", "0.2", "0.4"])


def test_production_coverage_and_out_of_time_checks():
    with FIXTURE.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    result = analyze(rows, AS_OF)
    assert result["overall"] == {
        "rows": 59,
        "accepted": 59,
        "excluded": 0,
        "batches": 59,
        "skus": 2,
        "stations": 1,
        "as_of": AS_OF,
        "start": "2022-07-22T11:58:04",
        "end": "2023-02-10T15:30:32",
    }
    small, large = result["groups"]
    assert (small["sku"], small["samples"], small["units"]) == ("3L", 39, 46041)
    assert (large["sku"], large["samples"], large["units"]) == ("5L", 20, 14847)
    assert small["p50_seconds"] == pytest.approx(11.87289916)
    assert large["p90_seconds"] == pytest.approx(25.58425738)
    assert [g["holdout_samples"] for g in result["groups"]] == [8, 4]
    assert [g["mae_seconds"] for g in result["groups"]] == pytest.approx([4986.898, 2455.785])
    assert analyze(rows[::-1], AS_OF)["groups"] == result["groups"]
    early = analyze(rows, "2022-07-22T20:46:55")
    assert early["overall"]["accepted"] == 1
    assert early["groups"][0]["p50_seconds"] == pytest.approx(31731 / 2849)
    assert early["groups"][0]["mae_seconds"] is None
    assert not analyze(rows, "2022-07-22T20:46:54")["groups"]


def _window(i, duration, start=None):
    beginning = datetime(2023, 1, 1) + timedelta(seconds=100 * i if start is None else start)
    return {
        **OBSERVATION,
        "batch_id": str(i),
        "quantity": 2,
        "start": beginning.isoformat(),
        "end": (beginning + timedelta(seconds=duration)).isoformat(),
    }


def test_last_fifth_is_never_used_for_the_error_forecast():
    # Earlier per-unit times 5, 10, 15, 20. Future elapsed time 75 for two units.
    rows = [_window(i, d) for i, d in enumerate([10, 20, 30, 40, 75])]
    report = analyze(rows, AS_OF)
    group = report["groups"][0]
    assert group["p50_seconds"] == 15
    assert group["p90_seconds"] == pytest.approx(30.5)
    assert group["median_lot_seconds"] == 30
    assert group["training_p50_seconds"] == 12.5
    assert group["mae_seconds"] == 50
    assert group["bias_seconds"] == -50
    assert report["observations"][-1]["predicted_lot_seconds"] == 25
    assert report["observations"][-1]["error_seconds"] == -50
    assert "split" not in rows[0]


def test_tied_starts_stay_together_and_crossing_lots_never_train():
    rows = [_window(i, 20) for i in range(4)]
    rows += [_window(4, 300), _window(5, 40), _window(6, 60, start=500)]
    report = analyze(rows, AS_OF)
    group = report["groups"][0]
    assert group["holdout_samples"] == 2
    assert group["crossing_samples"] == 1
    assert group["train_samples"] == 4
    assert group["mae_seconds"] == 30
    tied = analyze([_window(i, 20, start=0) for i in range(5)], AS_OF)["groups"][0]
    assert tied["holdout_samples"] == 5
    assert tied["mae_seconds"] is None


def test_repeated_visit_keys_are_audited_and_future_rows_do_not_contaminate():
    duplicate = {**OBSERVATION, "quantity": 60}
    future = {**OBSERVATION, "end": "2024-01-02T00:00:00"}
    station = {**OBSERVATION, "station": "Pack"}
    result = analyze([OBSERVATION, duplicate, future, station], AS_OF)
    assert result["overall"]["accepted"] == 2
    assert result["overall"]["batches"] == 1
    assert result["overall"]["stations"] == 2
    assert [e["row"] for e in result["exceptions"]] == [3, 4]
    conflicting = analyze([OBSERVATION, {**duplicate, "quantity": "5"}], AS_OF)
    assert conflicting["overall"]["accepted"] == 0
    assert all("conflicting" in e["reason"] for e in conflicting["exceptions"])


def test_time_offsets_preserve_elapsed_time_and_naive_clocks_remain_separate():
    offset = {
        **OBSERVATION,
        "start": "2023-01-01T10:00:00+02:00",
        "end": "2023-01-01T09:30:00+01:00",
    }
    result = analyze([offset, OBSERVATION], "2023-01-01T08:30:00Z")
    assert result["overall"]["accepted"] == 1
    assert result["overall"]["start"] == "2023-01-01T08:00:00+00:00"
    assert result["groups"][0]["median_lot_seconds"] == 1800
    assert result["exceptions"][0]["field"] == "start"


@pytest.mark.parametrize("quantity", [True, None, 2.5, 0, -1, "nan", "1.5", "1e2", "1" * 10000])
def test_bad_production_quantity(quantity):
    result = analyze([{**OBSERVATION, "quantity": quantity}], AS_OF)
    assert result["exceptions"][0]["field"] == "quantity"
    assert result["groups"] == []


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("start", "2023-02-31T23:59:59"),
        ("end", "2023-01-02T10:00:00"),
        ("end", "2023-01-02T11:00:00.001"),
        ("end", "2023-01-02"),
        ("station", " "),
        ("batch_id", "=SUM(A:A)"),
        ("sku", "constructor"),
    ],
)
def test_bad_observations_do_not_poison_other_groups(field, bad):
    report = analyze([{**OBSERVATION, field: bad}, OBSERVATION], AS_OF)
    assert report["overall"]["accepted"] == report["overall"]["excluded"] == 1
    assert report["exceptions"][0]["field"] == field


def test_as_of_row_limit_and_unknown_field_handling():
    with pytest.raises(ValueError, match="as_of"):
        analyze([], "today")
    with pytest.raises(ValueError, match="25000"):
        analyze([OBSERVATION] * (MAX_ROWS + 1), AS_OF)
    assert analyze([], AS_OF)["overall"]["start"] is None
    report = analyze([{**OBSERVATION, "email": "private text"}], AS_OF)
    assert report["exceptions"][0]["field"] == "columns"
    assert "private text" not in json.dumps(report)
