"""Read-only factory analysis for the bundled rate example."""

from functools import lru_cache
from pathlib import Path

from .config import load_multi_stage_scenarios
from .dashboard import build_dashboard_html
from .multi_stage_comparison import compare_multi_stage_scenarios
from .multi_stage_decision import choose_best_multi_stage_scenario


@lru_cache(maxsize=1)
def factory_page() -> str:
    """Render the CLI dashboard in memory without touching local exports."""
    package = Path(__file__).resolve().parent
    example = package / "fixtures" / "factory.json"
    if not example.is_file():
        example = package.parents[1] / "examples" / "multi_stage_scenarios.json"
    rows = compare_multi_stage_scenarios(load_multi_stage_scenarios(example))
    html = build_dashboard_html(rows, choose_best_multi_stage_scenario(rows))

    # Keep web navigation out of standalone, portable HTML exports.
    main = '<main class="shell">'
    navigation = (
        '<nav aria-label="Planner" style="margin-bottom:16px">'
        '<a href="/" style="color:#155e66;font-weight:bold">'
        '<span aria-hidden="true">← </span>Back to shipping planner</a></nav>'
    )
    return html.replace(main, main + navigation, 1)
