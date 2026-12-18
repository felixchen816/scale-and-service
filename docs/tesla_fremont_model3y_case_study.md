# Fremont Model 3/Y capacity calibration

This synthetic example calibrates demand to a published installed capacity assumption. Tesla’s [Q4 2024 update, released 29 January 2025](https://ir.tesla.com/_flysystem/s3/sec/000162828025002993/tsla-20250129-gen.pdf#page=11) lists **more than 550,000** vehicles per year of installed capacity for California Model 3/Y production. Installed capacity and actual production can differ. This example uses the threshold of 550,000 to set the arrival rate. The same number is the target of the scale check, so agreement offers no independent predictive validation.

## Assumptions and arithmetic

- A continuous 365-day year gives 550,000 / 365 / 24 ≈ 62.79 vehicles per hour, or 1.0464231354642313 per minute as entered in [the fixture](../examples/tesla_fremont_model3y_scenario.json).
- The line starts empty and runs for seven days, or 10,080 minutes. A residual fractional release carries between minutes.
- The six illustrative stages cover stamping, casting, body welding, paint, battery and drive-unit installation, then final assembly and test. Stamping uses ten parallel servers at five minutes each. Each subsequent stage uses eleven servers at ten minutes each, a nominal 66 units per hour.
- All station assumptions, routes, outages and stress patterns are synthetic. No private factory data was used. Service is deterministic, buffers are unlimited, and the example omits labor constraints, multiple product routes, rework and supply interruptions.

## Reproduce the scale check

```bash
.venv/bin/python examples/run_simple_line.py \
  --multi-stage-config examples/tesla_fremont_model3y_scenario.json \
  --output-dir dist/fremont
.venv/bin/python scripts/verify_project.py
```

The FIFO 2.0 run released 10,547 whole units and completed 10,491. Five waited and 51 remained in service. Dividing by 168 hours yields 62.4464 completions per hour. Multiplying the unrounded rate by 8,760 yields 547,030.7 per year, 0.54% below the calibration target. Initial pipeline fill affects this extrapolation. A simulated one-unit gain in this window is too little evidence for a real capacity investment.

The verifier checks all 10,080 samples for conservation and requires annualized throughput within 1% of the assumed scale. It also checks [a separate one-day experiment](../examples/tesla_fremont_dynamic_scenario.json) with two demand surges, a lull, a ten-minute casting outage, a paint slowdown and five minutes of final assembly downtime. That run completed 1,438 of 1,585 released units. The paint queue peaked at 58 and ended at 57. These are simulated results.
