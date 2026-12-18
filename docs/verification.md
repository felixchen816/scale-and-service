# Local verification record

Run date 2026-12-18. The starting Git revision was `078f9c7eea2fae77129c40e5e3b64681a493fb66` on main. The release work is on a separate local `codex/production-shipping` checkout. The starting tree was clean. There was no repository AGENTS file. The previously existing checkout and its generated files were left untouched.

## Before editing

The original suite used pytest below 8.4 with the src path and declared no minimum Python version. In an isolated environment with CPython 3.12.15 and pytest 8.3.5, all 108 tests, the unmodified CLI and the full project verifier passed. There were no baseline command failures. The generated examples and logs were copied aside before implementation. The demo selected lower demand despite the same 19 completions as baseline. The [factory guide](factory.md) records the initial schedule-regression failures and the intentional output changes. New tests for delayed service, paused progress and fractional durations also failed against the original slot model.

## Release 3.0 checks

- The final locked install, wheel and isolated import passed. The verifier ran **475 tests** in 5.98 seconds on the main checkout, then compiled Python, ran the three CLI examples and checked the generated files. A separate warnings-as-errors run passed.
- A full-suite run encountered a dropped calculation worker during a shipment test. The adapter now retries a lost worker once within the existing slot and timeout. Tests force both successful recovery and repeated loss returning HTTP 503. They also check 429, 504 and slot release. The original disconnect's cause was not established.
- The [scale checks](scale.md) cover product tiers, production ceilings, split loads, lead-day arrivals, lost demand, inventory valuation, safety allocation, trip charges and operating ledgers. The HTTP tests reconcile daily balances, a 180-store capacity limit, a 50% added-capacity case, actual retail volume, identifier precision and the repeated-code budget.
- The public sources are separately documented. The [retail adapter](retail-source.md) regenerated 1,680 sales rows and 120 inventory snapshots from the publisher files. The [production adapter](production-source.md) reproduced the 59-row extract from the original workbook. The [shipment check](delivery-source.md) verified the unmodified CSV and 7,030 shipment IDs. The delivery audit found 798 late among 7,020 eligible records at December 31, 2015. The 10 excluded IDs had conflicting schedules.
- The [dispatch tests](dispatch.md) include packing, first remaining operation, downtime, multiple SKUs, a four-second miss, equality, invalid time-zone offsets, ambiguous local times, unpriced orders, actuals, 2,000 orders, misaligned imports and CSV totals. Workbook tests check round trips, header names, long IDs, duplicate columns, invalid references, file bounds and formulas.
- Chrome 159.0.8154.112 ran both browser scripts using the local ASGI service. The [network view](screenshots/network.png) and [small layout](screenshots/network-mobile.png) rendered without document overflow. Changing the fill target, store count and demand changed the decision. A [capacity test](screenshots/expansion.png) recovered 6,229 cases at a simulated $14.31 per-case revenue threshold. The [stock card](screenshots/stock-card.png) reconciled the beverage and [40-store](screenshots/retail.png) runs. Excel reopen, CSV column mapping and the 500-store selection passed.
- On the [dispatch board](screenshots/dispatch.png) the [quote detail](screenshots/offer.png) showed four seconds. The buffer rerun, downloaded manifest total, JSON/Excel reloads, [station schedule](screenshots/schedule.png), new packed-only plan, TSV paste, negative-price correction, P90 [production rates](screenshots/production.png) and [delivery lookup](screenshots/deliveries.png) passed. The negative price intentionally produced HTTP 422. Chrome print-to-PDF yielded one page on both default operations views.
- Both [container architectures and their measured workloads](release.md#local-image-evidence) passed. The local image ran as a non-root user on a read-only filesystem with no external network. The checks include the larger store network and two concurrent clients. These are sample workloads. [Full-detail dispatch memory](benchmarks.md) needs targeted staging checks before handling large concurrent uploads.

## Original factory and teaching verification

The following records the earlier release baseline retained in this checkout. The updated verifier and teaching browser script were rerun with version 3. The four-plan teaching example now opens at `/lab` instead of the root page.

| Check | Local result |
| --- | --- |
| Locked install and wheel | uv 0.13.5, Python 3.12.15. Built factory_twin 2.0.0. Isolated `python -I` imported the installed app and rendered both built-in pages. Templates, assets and three fixtures are in the wheel. |
| `.venv/bin/python scripts/verify_project.py` | 226 passed, compileall passed, three CLI runs and checks on generated files passed. The verifier uses temporary destinations. |
| `.venv/bin/python examples/run_simple_line.py` | One-machine comparison, multi-stage report, dashboard, charts and data exports generated. Baseline won the matched comparison. |
| Seven days | All 10,080 history rows reconcile. 10,547 released, 10,491 complete, 5 waiting, 51 assigned. See [calibration limits](tesla_fremont_model3y_case_study.md). |
| Hand ledger and freight | [Every station interval](flow.md#independent-ledger-for-the-invented-pickup-example), [four plans](planning.md#audit-the-invented-three-unit-case), both sides of the $60 threshold, cutoff flip, fractional packing, exact equality, unavailable pickup, incomplete last unit, no orders, no feasible plan and projected deliveries after shift end passed. |
| Disruption and accounting | The [shift trace](flow.md#synthetic-shift-trace), 48 plan totals, 38 distinct jobs per run, 144 small calendar cases against an independent counter and matched no-change replays passed. |
| HTTP | Both examples, simulated baseline, comparison, view, memo, CSV totals, reimport parity and both built-in pages passed. Malformed input, duplicate fields, precision, workload guards, independent simultaneous requests, HTTP 429 and timeout cancellation paths passed. The timeout test substitutes a blocked worker. |
| Browser | Playwright with installed Google Chrome 159.0.8154.112. Verified keyboard row selection, cutoff change, rerun, decision explanation, exports, page reload, import and identical results. Tested reset, tie, undo, clone, correction without lost values, 48-plan trace, busy recovery, empty, pending and unserved plans, broken JSON and factory navigation. Print-to-PDF produced one A4 page on the edited teaching case, shift and 96-plan input. The original teaching memo separately printed on one page. |
| Static checks | `git diff --check`, JavaScript syntax and `ruff check --select E4,E7,E9,F src scripts examples tests` passed. Broader Ruff defaults flag 13 style and exception-type suggestions in older modules and tests. |
| Container | Native Linux arm64 and emulated Linux amd64 passed non-root, health, packaged pages, decision, export and two-client stress checks. See [measured HTTP results](release.md#local-image-evidence) and [model timings](benchmarks.md). |

The local macOS environment flagged an editable install's path file as hidden. A locked non-editable install fixed package discovery. That install exposed an earlier test helper that recursively searched the virtual environment for `line.py`. It now imports the public package class directly. The verification command above passed on the installed environment.

### Reproduce the interface checks

```sh
.venv/bin/python scripts/check_browser.py --channel chrome --screenshots docs/screenshots
.venv/bin/python scripts/check_operations.py --channel chrome --screenshots docs/screenshots
```

Actual captures from the browser include the [laptop](screenshots/laptop.png) at 1366 × 850, [wide screen](screenshots/wide.png) at 1680 × 1050 and [mobile](screenshots/mobile.png) at 375 × 812. The mobile image includes the full scrollable document. The [earlier pickup](screenshots/earlier.png), [late shift order](screenshots/shift.png) and [mobile timeline](screenshots/shift-mobile.png) show different outcomes. The [stale](screenshots/stale.png), [busy](screenshots/busy.png), [validation](screenshots/error.png), [empty](screenshots/empty.png) and [infeasible](screenshots/infeasible.png) states use real UI rendering. The busy check deliberately holds a request before supplying a retry response.

The browser checks used reduced motion and a local loopback server. They do not establish device, screen-reader or cross-browser coverage. No hosted CI job, registry push, cloud deployment, IAM test, load test against a hosted service or real factory validation was performed. [The runbook](release.md) describes the remaining staging gates.
