# Factory-only analysis

Run these commands from the repository root in the project environment. Choose a new output directory to keep earlier exports.

```bash
.venv/bin/python examples/run_simple_line.py --output-dir dist/factory
.venv/bin/python examples/run_simple_line.py --output-dir dist/surge \
  --multi-stage-config examples/tesla_fremont_dynamic_scenario.json
.venv/bin/python scripts/verify_project.py
```

Open `factory_dashboard.html` in the output directory. With no flags the CLI still writes to the repository root. Explicit file paths take precedence over `--output-dir`. The verifier and tests now generate their own temporary files.

## Trace the default run

1. [The original JSON](../examples/multi_stage_scenarios.json) supplies a list of rate experiments. [The loader](../src/factory_twin/config.py) constructs ordered machines and a line for each. The baseline uses 60 minutes at one unit per minute with service times of 1, 3 and 2 minutes. All stations start empty.
2. [FIFO flow](flow.md) finishes the first unit at minute 6 and the nineteenth at minute 60. At the end, 40 units wait for the press and one is in service. Thus 60 released = 19 finished + 41 WIP. Nominal capacity is 20 per hour. This cold-start run achieves 19 per hour.
3. [Comparison](../src/factory_twin/multi_stage_comparison.py) uses the row named `baseline`, or the first row if absent. Eligible rows have the same operating inputs or a single decrease in base process time or increase in server count. [Selection](../src/factory_twin/multi_stage_decision.py) favors completed units, then lower total WIP, then smaller peak waiting queues, then file order. “Faster press” also adds downtime, “slow inspector” changes two machines, and “lower demand” removes half the releases. All three remain visible as experiments. Only the baseline qualifies in this file.
4. [Improvement trials](../src/factory_twin/improvement_plan.py) target the largest terminal waiting queue, breaking ties in route order. This heuristic can miss improvements elsewhere. Each scenario gets independent trials against its own workload, preserving the horizon, downtime, demand and machine schedules. The faster trial subtracts one minute from the target's base duration, capped at a 50% reduction. Scheduled durations remain absolute overrides. The parallel trial adds one identical server, up to 128. Options outside representable limits are skipped. The demand experiment scales the default and scheduled rates to 80% and receives no rank or gain. Derived settings are rounded to the supported input precision before simulation.
5. The baseline's faster and parallel press trials each finish 28 units. Nine additional completions divided by costs of 2 and 4 **score points** give 4.50 and 2.25 units per point. The faster trial wins. Points have no exchange rate or freight value. A positive output gain is required. Ties on benefit per point favor greater gain, then greater WIP reduction, then trial order. A matching named scenario must reproduce the exact operating input change. The parallel trial moves the nominal bottleneck from press to inspector even though the press still has the largest terminal queue.
6. Markdown and HTML show every scenario, trial changes and explanations. The selected row feeds `multi_stage_results.json`, history CSV and SVG. Each `input_diff` uses zero-based machine paths and records before and after values. The CSV separates the `arrivals` rate, integer `released` count, cumulative releases, waiting by stage, `in_service:<station>` and cumulative completions. A queue chart uses the largest final queue, falling back to the stage with the largest peak if no queue remains.

## Regression evidence and limits

At revision `078f9c7eea2fae77129c40e5e3b64681a493fb66` the checkout was clean. There were no repository-specific agent instructions. Pytest used `src` and `pytest<8.4`, with no declared Python minimum. An isolated CPython 3.12.15 environment with pytest 8.3.5 passed all 108 original tests, the CLI and the verifier. The original CLI selected lower demand on completion fraction and reported 41 press units in queue for the baseline.

Before the fixes, the five initial [matched-input regressions](../tests/test_matched_options.py) failed. In the 32-minute surge fixture the baseline has a zero default rate. Dropping its schedule made the faster trial complete zero units versus 11 under a direct replay in the old engine. The copied machines also lost their slowdown windows. The tests now compare every changed input and replayed output, verify identical no-change runs and prevent unmatched experiments from winning.

The one-machine classroom model retains `legacy-slot-1.0` for compatibility. It can count a service slot at minute zero. Use it with integer input only. All multi-stage and order decisions use the FIFO engine. The [seven-day calibration](tesla_fremont_model3y_case_study.md) and dynamic example remain separate synthetic tests.

The local rate loader accepts up to 256 KiB and 32 scenarios. Each allows up to 100,000 minutes, 100,000 units, 32 stages, 128 servers per stage, 128 windows per schedule and 500,000 unit visits. The loader caps combined base work at one million stage-minutes plus unit visits. Each scenario can trigger up to three further trials. Use decimal values that round-trip through Python floats with at most 18 decimal places. Schedules must fit the run and must not overlap within a schedule. Order lists belong only in the web scenario format.
