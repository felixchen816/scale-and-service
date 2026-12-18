"""Operational dispatch regression ledgers. Inputs use UTC seconds and USD cents."""

import json
from copy import deepcopy

from factory_twin.dispatch import dispatch, options


def lot(
    key="A",
    *,
    sku="S",
    qty=3,
    release=100,
    promise=140,
    pack=0,
    ready=None,
    lane="West",
    service="Truck",
    step=1,
):
    return {
        "id": key,
        "sku": sku,
        "lane": lane,
        "quantity": qty,
        "release": release,
        "promise": promise,
        "pack": pack,
        "ready": ready,
        "service": service,
        "step": step,
    }


def op(station="Press", *, sku="S", step=1, setup=1, unit=3):
    return {"sku": sku, "station": station, "step": step, "setup": setup, "unit": unit}


def quote(cutoff, *, departure=None, transit=10, cents=1000, lane="West", service="Truck"):
    return {
        "lane": lane,
        "service": service,
        "cutoff": cutoff,
        "departure": departure if departure is not None else cutoff,
        "transit": transit,
        "cents": cents,
    }


def board(*orders):
    return {
        "as_of": 100,
        "horizon": 200,
        "buffer": 0,
        "orders": list(orders),
        "routes": [op()],
        "stations": [{"station": "Press", "servers": 1}],
        "stops": [],
        "quotes": [quote(110), quote(130)],
        "changes": [],
    }


def test_nonpreemptive_due_date_priority_among_ready_lots():
    data = board(lot("A"), lot("B"), lot("C", release=104, promise=130))
    data["quotes"] = [quote(t) for t in (110, 120, 130)]
    result = dispatch(data)
    assert result["best_id"] == "edd"
    assert result["feasible"]
    before, _, after = result["plans"]
    # A runs to completion. The urgent lot C joins before B starts.
    assert [r["ready"] for r in before["orders"]] == [110, 120, 130]
    assert [r["ready"] for r in after["orders"]] == [110, 130, 120]
    assert before["late_seconds"] == 10
    assert after["on_time"] == 3
    assert "same service" in after["orders"][2]["reason"]
    assert after["orders"][2]["arrival"] == data["orders"][2]["promise"]


def test_repeated_stations_shared_between_skus_and_partially_processed_lots():
    data = board(lot("A"), lot("B", sku="B", release=110), lot("C", sku="B", step=2))
    data["stations"].append({"station": "Mill", "servers": 1})
    data["routes"] += [
        op("Mill", step=2),
        op(step=3),
        op("Mill", sku="B"),
        op(sku="B", step=2),
    ]
    baseline = dispatch(data)["plans"][0]
    a, b, c = baseline["orders"]
    # At t=110 the original order of input breaks the tie at the mill.
    assert [(s["station"], s["start"], s["finish"]) for s in a["trace"]] == [
        ("Press", 100, 110),
        ("Mill", 110, 120),
        ("Press", 120, 130),
    ]
    assert [(s["start"], s["finish"]) for s in b["trace"]] == [(120, 130), (130, 140)]
    assert len(c["trace"]) == 1
    assert c["trace"][0]["step"] == 2
    assert c["ready"] == 120
    assert baseline["stations"][0]["demand_seconds"] == 40
    assert baseline["stations"][1]["demand_seconds"] == 20


def test_fifo_preexisting_backlog_tied_during_reopening():
    data = board(lot("recent", release=95), lot("old", release=80))
    data["stops"] = [{"station": "Press", "start": 99, "end": 110}]
    plan = dispatch(data)["plans"][0]
    assert [row["ready"] for row in plan["orders"]] == [130, 120]
    assert plan["stations"][0]["peak_queue"] == 2


def test_pause_resume_excludes_outage_from_busy_time_and_counts_partial_work():
    data = board(lot("A", qty=3), lot("B", qty=5), lot("C", qty=1))
    data["horizon"] = 121
    data["stops"] = [
        {"station": "Press", "start": 102, "end": 105},
        {"station": "Press", "start": 109, "end": 113},
    ]
    plan = dispatch(data)["plans"][0]
    a, b, c = plan["orders"]
    assert a["ready"] == 117
    assert a["trace"][0]["earned_seconds"] == 10
    assert b["status"] == c["status"] == "Pending"
    assert b["trace"][0]["earned_seconds"] == 4
    assert b["trace"][0]["finish"] is None
    assert c["trace"][0]["start"] is None
    assert plan["wip"] == 6 and plan["units"] == 3
    station = plan["stations"][0]
    assert station["in_service"] == station["final_queue"] == 1
    assert station["wip"] == 6
    assert station["busy_seconds"] == station["budget_seconds"] == 14
    assert station["utilization"] == 1
    assert plan["open"] == 2 and plan["total_cents"] is None
    assert plan["freight_cents"] == 1000


def test_exact_outage_start_completion_and_horizon_boundary():
    data = board(lot("A"), lot("B", pack=5), lot("C"))
    data["stops"] = [{"station": "Press", "start": 110, "end": 115}]
    data["horizon"] = 125
    plan = dispatch(data)["plans"][0]
    a, b, c = plan["orders"]
    assert a["ready"] == 110
    assert b["trace"][0]["start"] == 115
    assert b["trace"][0]["finish"] == 125
    assert b["ready"] == b["departure"] == 130
    assert c["trace"][0]["start"] is None
    assert b["status"] == "On time" and c["status"] == "Pending"


def test_recovery_priority_when_all_servers_stopped():
    data = board(lot())
    data["stops"] = [{"station": "Press", "start": 100, "end": 200}]
    result = dispatch(data)
    assert not result["feasible"]
    station = result["plans"][0]["stations"][0]
    assert station["budget_seconds"] == 0
    assert station["utilization"] == 0
    assert station["wip"] == 3


def test_capacity_vs_freight_with_quote_variation_and_stable_tie():
    data = board(lot("A", promise=120), lot("B", promise=120))
    data["quotes"] = [
        quote(110),
        quote(130, cents=800),
        quote(120, service="Air", cents=2500, transit=0),
    ]
    data["changes"] = [{"station": "Press", "servers": 2, "cents": 1250}]
    result = dispatch(data)
    assert result["best_id"] == "fifo-1"
    before, switched, _, improved, _ = result["plans"]
    assert before["total_cents"] == 1800 and before["on_time"] == 1
    assert switched["on_time"] == 2 and switched["total_cents"] == 3500
    assert switched["orders"][1]["service"] == "Air"
    assert improved["total_cents"] == 3250
    assert improved["capacity_cents"] == 1250
    assert improved["change"]["before_servers"] == 1
    assert [r["trace"][0]["server"] for r in improved["orders"]] == [1, 2]
    data["changes"][0]["cents"] = 1500
    assert dispatch(data)["best_id"] == "fifo"
    data["buffer"] = 1
    assert dispatch(data)["best_id"] == "fifo-1"  # Both now need Air.


def test_changes_are_mutually_exclusive_and_charged_once():
    data = board(lot("A"), lot("B"), lot("C"))
    data["changes"] = [
        {"station": "Press", "servers": 2, "cents": 10},
        {"station": "Press", "servers": 3, "cents": 20},
    ]
    data["quotes"] = [quote(110)]
    result = dispatch(data)
    assert result["best_id"] == "fifo-2"
    assert [p["capacity_cents"] for p in result["plans"]] == [0, 0, 0, 10, 10, 20, 20]
    assert result["plans"][-1]["total_cents"] == 3020


def test_prepacked_bypass_and_buffer_with_no_past_departure():
    data = board(lot("A", ready=50, release=10), lot("B", ready=250, promise=270))
    data["stations"] = data["routes"] = []
    data["buffer"] = 5
    data["quotes"] = [quote(90), quote(104), quote(105), quote(255)]
    plan = dispatch(data)["plans"][0]
    a, b = plan["orders"]
    assert a["ready"] == 50 and a["trace"] == []
    assert a["departure"] == 105 and a["slack"] == 0
    assert a["missed_cutoff"] == 104
    assert b["departure"] == 255 and b["arrival"] == 265
    assert plan["fixed_units"] == 6 and plan["produced_units"] == 0


def test_quote_cutoff_order_can_differ_from_departure_order():
    data = board(lot())
    data["quotes"] = [
        quote(100, departure=112),
        quote(110, departure=160, cents=10),
        quote(115, departure=120, cents=2200),
        quote(116, departure=130, cents=200),
        quote(110, lane="Other"),
        quote(105, service="Expired"),
    ]
    choices = {q["service"]: q for q in options(data, "A", 110)}
    assert choices["Truck"]["missed_cutoff"] == 100
    assert choices["Truck"]["departure"] == 120
    assert choices["Truck"]["slack"] == 5
    assert choices["Truck"]["freight_cents"] == 2200
    assert choices["Expired"]["missed"] and choices["Expired"]["arrival"] is None
    assert all(q["arrival"] is None for q in options(data, "A", None))


def test_unserved_requested_preserved_and_alternate_is_available():
    data = board(lot(service="Unavailable"))
    result = dispatch(data)
    baseline = result["plans"][0]
    assert baseline["total_cents"] is None and baseline["open"] == 1
    assert baseline["orders"][0]["status"] == "Unserved"
    assert baseline["orders"][0]["service"] == "Unavailable"
    assert result["feasible"] and result["best_id"] == "fifo"


def test_no_quotes_no_order_and_nearest_plan():
    data = board(lot(service="", promise=110))
    data["quotes"] = [quote(110), quote(112, service="Faster", transit=1, cents=3000)]
    result = dispatch(data)
    assert not result["feasible"]
    assert result["plans"][0]["late_seconds"] == 10  # Default cheapest quote.
    assert result["best_id"] == "fifo"
    assert result["plans"][1]["late_seconds"] == 3
    data["quotes"] = []
    plan = dispatch(data)["plans"][0]
    assert plan["orders"][0]["status"] == "Unserved"
    assert plan["total_cents"] is None and plan["orders"][0]["service"] is None
    assert not dispatch(board())["feasible"]


def test_deterministic_local_and_setup_only():
    data = board(lot(release=101, qty=80))
    data["routes"] = [op(setup=6, unit=0)]
    plain = deepcopy(data)
    result = dispatch(data)
    assert result == json.loads(json.dumps(dispatch(data)))
    assert data == plain
    assert result["plans"][0]["orders"][0]["ready"] == 107


def test_fractional_per_unit_durations_round_up_once_per_operation():
    from decimal import Decimal

    data = board(lot(qty=7))
    data["routes"] = [op(setup=2, unit=Decimal("0.333"))]
    trace = dispatch(data)["plans"][0]["orders"][0]["trace"]
    assert trace[0]["service_seconds"] == 5
    assert trace[0]["finish"] == 105


def test_quote_index_agrees_with_direct_departure_search():
    data = board(lot())
    data["quotes"] = [
        quote(99 + (t * 13) % 23, departure=t + 125, cents=1000 - 20 * t) for t in range(25)
    ]
    data["buffer"] = 2
    for ready in range(95, 125):
        usable = [
            q for q in data["quotes"] if q["cutoff"] >= max(ready, data["as_of"]) + data["buffer"]
        ]
        (candidate,) = options(data, "A", ready)
        expected = min(usable, key=lambda q: q["departure"], default=None)
        assert candidate["departure"] == (expected["departure"] if expected else None)
        assert candidate["freight_cents"] == (expected["cents"] if expected else None)


def test_service_credit_against_integer_second_ledger():
    for mask in range(32):
        data = board(lot(release=102))
        data["horizon"] = 114
        data["stops"] = [
            {"station": "Press", "start": 102 + i, "end": 103 + i}
            for i in range(5)
            if mask & (1 << i)
        ]
        blocked = {s["start"] for s in data["stops"]}
        available = [t for t in range(102, 114) if t not in blocked]
        trace = dispatch(data)["plans"][0]["orders"][0]["trace"][0]
        assert trace["start"] == available[0]
        assert trace["earned_seconds"] == min(len(available), 10)
        assert trace["finish"] == (available[9] + 1 if len(available) >= 10 else None)


def populated(count):
    """Deterministic 12-hour benchmark fixture, durations in seconds."""
    from decimal import Decimal

    assert count in (1000, 2000)
    start = 1_798_761_600
    rows = [
        lot(
            f"Order-{i}",
            sku=f"S{i % 16}",
            qty=1 + i % 17,
            release=start + 10 * i,
            promise=start + 18000 + 10 * i,
            pack=240,
            service="T0",
        )
        for i in range(count)
    ]
    data = board(*rows)
    data.update(as_of=start, horizon=start + 43200, buffer=120)
    data["stations"] = [{"station": f"W{i}", "servers": 1} for i in range(32)]
    data["stops"] = [
        {"station": f"W{i}", "start": start + t, "end": start + t + 60}
        for i in range(32)
        for t in range(0, 78 * 540, 540)
    ]
    data["routes"] = [
        op(
            f"W{(sku + 16 * (step - 1)) % 32}",
            sku=f"S{sku}",
            step=step,
            setup=20,
            unit=Decimal("3.275"),
        )
        for sku in range(16)
        for step in (range(1, 4) if sku < 8 else range(1, 3))
    ]
    data["quotes"] = [
        quote(
            start + 45 * i,
            service=f"T{s}",
            departure=start + 45 * i + 60,
            transit=9000 - 600 * s,
            cents=1500 + 100 * s,
        )
        for s in range(10)
        for i in range(1000)
    ]
    data["changes"] = [{"station": "W0", "servers": n, "cents": n * 2000} for n in (2, 3)]
    return data


def test_batch_scale_and_accounting():
    data = populated(2000)
    reports = dispatch(data)["plans"]
    assert len(reports) == 7
    units = sum(order["quantity"] for order in data["orders"])
    for plan in reports:
        assert plan["units"] == units
        assert plan["wip"] == 0
        assert sum(len(o["trace"]) for o in plan["orders"]) == 5000
        assert plan["on_time"] == 2000
        assert plan["total_cents"] == plan["capacity_cents"] + 2000 * 1500
        assert all(w["busy_seconds"] == w["demand_seconds"] for w in plan["stations"])


if __name__ == "__main__":
    # Run one workload per fresh interpreter to isolate peak resident memory.
    import gc
    import resource
    import statistics
    import sys
    import time

    dataset = populated(int(sys.argv[1]))
    dispatch(dataset)
    samples = []
    for _ in range(20):
        gc.collect()
        then = time.perf_counter_ns()
        plans = dispatch(dataset)
        samples.append((time.perf_counter_ns() - then) / 1e6)
        del plans
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        f"{len(dataset['orders'])} orders, dispatch wall time in ms "
        f"p50 {statistics.median(samples):.2f}, p95 {sorted(samples)[18]:.2f}, "
        f"max {max(samples):.2f}, peak RSS {rss / (1024**2 if sys.platform == 'darwin' else 1024):.2f} MiB"
    )
