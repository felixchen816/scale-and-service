"""Selection within a common demand and operating scenario."""


def choose_best_multi_stage_scenario(rows):
    """Prefer higher output on matched inputs, then lower WIP and peak queues."""
    if not rows:
        raise ValueError("at least one scenario row is required")
    matched = [row for row in rows if row.get("matched", True)]
    if not matched:
        raise ValueError("at least one matched scenario row is required")
    return max(
        matched,
        key=lambda row: (
            row["completed"],
            -row["total_wip"],
            -row.get("largest_max_queue", 0),
        ),
    )
