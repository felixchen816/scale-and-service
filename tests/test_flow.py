"""Fixed ledgers and edge cases for FIFO flow, independent of freight selection."""

from fractions import Fraction

import pytest

from factory_twin.line import ProductionLine
from factory_twin.machine import Machine
from factory_twin.multi_stage import simulate_production_line


def run(machines, count=1, release=0, minutes=30):
    from factory_twin.multi_stage import simulate_orders

    return simulate_orders(
        ProductionLine(machines),
        minutes,
        [{"id": "A", "release": release, "quantity": count}],
    )


def test_delayed_first_release_requires_full_service():
    metrics = simulate_production_line(
        ProductionLine([Machine("press", 3)]),
        5,
        0,
        ({"start": 3, "end": 4, "value": 1},),
    )
    assert metrics["completed"] == 0
    assert metrics["final_queue_lengths"] == {"press": 0}
    assert metrics["in_service"] == {"press": 1}


def test_paused_service_carries_across_outage():
    press = Machine("press", 3, downtime_minutes=(1, 2))
    metrics = simulate_production_line(ProductionLine([press]), 4, 1)
    assert metrics["completed"] == 0
    assert metrics["in_service"] == {"press": 1}
    jobs = run([press], count=2)["jobs"]
    assert [job["finish"] for job in jobs] == [5, 8]
    assert run([press], release=1)["jobs"][0]["steps"][0]["start"] == 3


def test_fractional_service_accumulates_exactly():
    metrics = simulate_production_line(ProductionLine([Machine("press", 0.1)]), 1, 10)
    assert metrics["completed"] == 10
    job = run([Machine("mill", 0.1), Machine("wash", 0.2)], release=0.1)["jobs"][0]
    assert job["finish"] == Fraction(2, 5)


def test_service_credit_crosses_both_edges_of_a_slowdown():
    mill = Machine("mill", 3, process_time_schedule=({"start": 1, "end": 3, "value": 9},))
    # At t=3 each server has earned 1/3 + 2/9. Another 4/9 * 3 minutes remain.
    jobs = run([mill], count=2)["jobs"]
    assert [j["finish"] for j in jobs] == [Fraction(13, 3), Fraction(22, 3)]


@pytest.mark.parametrize(
    "servers, expected",
    [
        (
            1,
            [
                [(0, 1), (1, 4), (4, 6)],
                [(1, 2), (4, 7), (7, 9)],
                [(2, 3), (7, 10), (10, 12)],
            ],
        ),
        (
            2,
            [
                [(0, 1), (1, 4), (4, 6)],
                [(1, 2), (2, 5), (6, 8)],
                [(2, 3), (4, 7), (8, 10)],
            ],
        ),
    ],
)
def test_teaching_case_matches_hand_ledgers(servers, expected):
    metrics = run([Machine("cut", 1), Machine("press", 3, servers), Machine("check", 2)], 3)
    assert [
        [(s["start"], s["finish"]) for s in job["steps"]] for job in metrics["jobs"]
    ] == expected
    assert metrics["bottleneck_machine"] == ("press" if servers == 1 else "check")
    assert metrics["total_wip"] == 0


def test_fifo_ties_and_cutoff_at_horizon():
    from factory_twin.multi_stage import simulate_orders

    metrics = simulate_orders(
        ProductionLine([Machine("A", 1, 2), Machine("B", 1)]),
        2,
        [
            {"id": "z", "release": 1, "quantity": 1},
            {"id": "b", "release": 0, "quantity": 2},
            {"id": "a", "release": 0, "quantity": 1},
        ],
    )
    jobs = metrics["jobs"]
    assert [job["id"] for job in jobs] == ["b-1", "b-2", "a-1", "z-1"]
    assert [job["finish"] for job in jobs] == [2, None, None, None]
    assert [job["steps"][0]["server"] for job in jobs] == [1, 2, 1, 2]
    assert metrics["in_service"] == {"A": 0, "B": 0}
    assert metrics["final_queue_lengths"] == {"A": 0, "B": 3}
    assert jobs[1]["steps"][-1]["start"] is None
    assert jobs[-1]["steps"][-1]["ready"] == 2


def test_fractional_residual_carries_through_rate_change():
    metrics = simulate_production_line(
        ProductionLine([Machine("press", 1)]),
        11,
        0.1,
        ({"start": 9, "end": 10, "value": 0.5},),
    )
    assert [row["released"] for row in metrics["arrival_history"]] == [0] * 9 + [1, 0]
    assert metrics["arrivals"] == metrics["completed"] == 1
    assert metrics["arrival_residual"] == 0.5


def test_history_is_conserved_in_surge_with_overlapping_disruption():
    metrics = simulate_production_line(
        ProductionLine(
            [
                Machine("first", 1.1, 3),
                Machine(
                    "second",
                    1.2,
                    2,
                    downtime_minutes=(1, 2, 8),
                    process_time_schedule=({"start": 1, "end": 5, "value": 2.4},),
                ),
            ]
        ),
        12,
        1.5,
        ({"start": 2, "end": 6, "value": 4.5},),
    )
    for arrivals, queue, serving, done in zip(
        metrics["arrival_history"],
        metrics["queue_history"],
        metrics["in_service_history"],
        metrics["completed_history"],
        strict=True,
    ):
        assert 0 <= serving["first"] <= 3
        assert 0 <= serving["second"] <= 2
        wip = sum(queue[k] + serving[k] for k in ["first", "second"])
        assert arrivals["cumulative_arrivals"] == wip + done["completed"]


def test_exact_downtime_boundary_and_horizon():
    metrics = run([Machine("A", 1, downtime_minutes=(1,))], count=2, minutes=3)
    assert [j["finish"] for j in metrics["jobs"]] == [1, 3]
    assert metrics["total_wip"] == 0


def test_duplicate_ids_and_duplicate_station_names_rejected():
    from factory_twin.multi_stage import simulate_orders

    order = {"id": "A", "release": 0, "quantity": 1}
    with pytest.raises(ValueError):
        simulate_orders(ProductionLine([Machine("a", 1)]), 5, [order, order])
    with pytest.raises(ValueError):
        run([Machine("a", 1), Machine("a", 2)])


@pytest.mark.parametrize("number", [0, -1, True, float("nan"), float("inf"), 1e-19])
def test_invalid_duration(number):
    with pytest.raises(ValueError):
        run([Machine("a", number)])


def test_overlap_rejected_and_touching_windows_valid():
    first = {"start": 0, "end": 2, "value": 2}
    second = {"start": 1, "end": 3, "value": 1}
    with pytest.raises(ValueError):
        run([Machine("a", 1, process_time_schedule=(first, second))])
    with pytest.raises(ValueError):
        simulate_production_line(ProductionLine([Machine("a", 1)]), 10, 1, (second, first))
    second["start"] = 2
    assert run([Machine("a", 1, process_time_schedule=(second, first))])["completed"] == 1


def test_calendar_matches_independent_eighth_minute_counter():
    # For one job released at 1/2 with process times in {1, 2, 4}, each
    # service transition is on this exact grid. No inverse calendar required.
    for pattern in range(16):
        down = tuple(t for t in range(4) if pattern & (1 << t))
        for base in (1, 2, 4):
            for override in (1, 2, 4):
                station = Machine(
                    "mill",
                    base,
                    downtime_minutes=down,
                    process_time_schedule=({"start": 2, "end": 4, "value": override},),
                )
                credit = 0
                for tick in range(4, 8 * 8):
                    minute = tick // 8
                    if minute not in down:
                        duration = override if 2 <= minute < 4 else base
                        credit += 4 // duration
                    if credit == 32:
                        break
                assert credit == 32
                elapsed = run([station], release=0.5, minutes=8)["jobs"][0]["finish"]
                assert elapsed == Fraction(tick + 1, 8)


def test_empty_no_change_and_history_independence():
    from factory_twin.multi_stage import simulate_orders

    line = ProductionLine([Machine("A", 0.3), Machine("B", 1.7, 2, downtime_minutes=(1,))])
    assert simulate_orders(line, 10, [])["jobs"] == []
    assert simulate_production_line(line, 0, 1)["total_wip"] == 0
    orders = [{"id": "Q", "release": 0.4, "quantity": 10}]
    full = simulate_orders(line, 5, orders)
    assert simulate_orders(line, 5, orders) == full
    brief = simulate_orders(line, 5, orders, history=False)
    for k in full:
        assert brief[k] == ([] if k.endswith("_history") else full[k])


def test_rate_and_order_replay():
    # Same releases, different arrival sources.
    from factory_twin.multi_stage import simulate_orders

    line = ProductionLine([Machine("A", 0.3, 2), Machine("B", 1.7, downtime_minutes=(1,))])
    rate = simulate_production_line(line, 5, 1.5)
    orders = [{"id": str(t), "release": t, "quantity": 1 + t % 2} for t in range(5)]
    explicit = simulate_orders(line, 5, orders)
    for k in ("queue_history", "completed_history", "in_service_history", "max_queue_lengths"):
        assert rate[k] == explicit[k]


def test_validate_before_materializing_a_surge():
    from factory_twin.multi_stage import validate_rate

    line = ProductionLine([Machine("A", 1)])
    with pytest.raises(ValueError, match="100000 units"):
        validate_rate(line, 2, 1, ({"start": 1, "end": 2, "value": 100000},))
    with pytest.raises(ValueError, match="reserved"):
        validate_rate(ProductionLine([Machine("minute", 1)]), 2, 1)
    with pytest.raises(ValueError):
        validate_rate(line, 120, float("inf"))
    with pytest.raises(ValueError):
        validate_rate(line, 120, True)
    with pytest.raises(ValueError):
        run([Machine("A", 1)], release=30)


def test_downtime_blocks_dispatch_until_recovery():
    metrics = run([Machine("A", 1, downtime_minutes=(0, 1))], 2, minutes=2)
    assert metrics["in_service"]["A"] == 0
    assert metrics["final_queue_lengths"]["A"] == 2
    assert all(j["steps"][0]["start"] is None for j in metrics["jobs"])
