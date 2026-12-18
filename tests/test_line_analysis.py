from factory_twin.line_analysis import (
    explain_queue_bottleneck,
    find_queue_bottleneck,
    recommend_line_action,
)


def test_three_stage_queue_bottleneck():
    metrics = {"cutter": 0, "press": 41, "inspector": 0}

    # Verify bottleneck detection
    assert find_queue_bottleneck(metrics) == "press"

    # Verify explanation text
    explanation = explain_queue_bottleneck(metrics)
    assert "press" in explanation
    assert "largest terminal waiting queue" in explanation

    # Verify recommendation options
    rec = recommend_line_action(metrics)
    assert "shorter press process time" in rec
    assert "parallel press capacity" in rec
    assert "same releases" in rec


def test_empty_or_zero_queues():
    zero_metrics = {"cutter": 0, "press": 0, "inspector": 0}
    assert find_queue_bottleneck(zero_metrics) == "none"
    assert "No queue bottleneck" in explain_queue_bottleneck(zero_metrics)
    assert "Check peak queues" in recommend_line_action(zero_metrics)

    empty_metrics = {}
    assert find_queue_bottleneck(empty_metrics) == "none"


def test_nested_metrics_dictionary():
    nested_metrics = {
        "cutter": {"queue_length": 2},
        "press": {"queue_length": 15},
        "inspector": {"queue_length": 1},
    }
    assert find_queue_bottleneck(nested_metrics) == "press"
    assert "press has the largest terminal waiting queue" in explain_queue_bottleneck(nested_metrics)