"""High-level analytics and decision helpers for factory production lines."""

from typing import Any


def find_queue_bottleneck(metrics: dict[str, Any]) -> str:
    """Identify the station/machine with the largest accumulated queue length.

    Args:
        metrics: Dictionary mapping stage/machine names to queue lengths or metric dicts.
                 e.g. {"cutter": 0, "press": 41, "inspector": 0} or nested metrics.

    Returns:
        The name of the bottleneck station, or "none" if all queues are zero or metrics is empty.
    """
    if not metrics:
        return "none"

    # Extract numeric queue lengths whether metrics is dict[str, int] or dict[str, dict]
    queues = {}
    for key, val in metrics.items():
        if isinstance(val, dict):
            queues[key] = val.get("queue_length", val.get("queue", 0))
        else:
            queues[key] = val

    max_stage = max(queues, key=queues.get)
    if queues[max_stage] <= 0:
        return "none"

    return max_stage


def explain_queue_bottleneck(metrics: dict[str, Any]) -> str:
    """Provide a human-readable explanation of the queue bottleneck.

    Args:
        metrics: Dictionary mapping stage/machine names to queue lengths.

    Returns:
        Explanation string explaining which station accumulated the largest queue.
    """
    bottleneck = find_queue_bottleneck(metrics)
    if bottleneck == "none":
        return "No queue bottleneck identified across the line."

    return f"The {bottleneck} has the largest terminal waiting queue. Test capacity changes to measure their effect."


def recommend_line_action(metrics: dict[str, Any]) -> str:
    """Generate an actionable recommendation to resolve the queue bottleneck.

    Args:
        metrics: Dictionary mapping stage/machine names to queue lengths.

    Returns:
        Recommendation string proposing capacity, timing, or arrival adjustments.
    """
    bottleneck = find_queue_bottleneck(metrics)
    if bottleneck == "none":
        return (
            "No terminal queue. Check peak queues and in-service units before drawing conclusions."
        )

    return (
        f"Test whether shorter {bottleneck} process time or parallel {bottleneck} capacity "
        "improves output with the same releases."
    )
