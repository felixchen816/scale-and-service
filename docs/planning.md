# Production and shipping decisions

## What qualifies

Version 1 scenarios use whole units and elapsed minutes from shift start. Each order releases its units together. Only listed orders enter the line. For each production setup the [FIFO engine](flow.md) provides each unit's completion time. The order finishes at the **last** completion. Add the order's pack-out duration once to obtain readiness.

For each eligible service choose its first departure at or after readiness. Add transit once. Equality at both pickup and promise counts. A missing departure is unserved, an unfinished order is pending, and either leaves the order open. A known late arrival is a complete but infeasible shipment. Lateness is the positive part of arrival minus promise. Aggregate lateness sums only known values. No total cost is quoted when any shipment is missing. Individual known charges remain in the breakdown.

The production horizon includes completions at its boundary. Finished units may pack, depart or arrive later. The response flags promises and arrivals beyond that window. All deliveries are projections. The simulator makes no observations of real delivery.

## Which alternatives are compared

[The planner](../src/factory_twin/planning.py) evaluates unchanged production followed by each single listed intervention in input order. No stacking. A parallel change sets the new **total** identical server count. A faster change sets the new base minutes per unit. Both retain all downtime and absolute process-time windows. Each run has the same shift, orders, promise times and eligibility.

For each line the planner takes the Cartesian product of service IDs in order-list order. A missing eligible service still creates one unserved entry. The first service for each order on the unchanged line defines baseline P01. In the results, each plan references its zero-based production run and lists differences from P01. IDs are local to the comparison. The first order is the outer loop, the last varies fastest.

- Feasible means at least one order, every order shipped and every projected delivery on time. Minimize integer cents equal to one incremental line charge plus one quote per order. Equal totals use the first enumerated plan. The decision card compares to the cheapest feasible different line, falling back to another feasible freight choice. It lists tied IDs separately.
- With no feasible plan, show up to three nearest alternatives. Prefer more on time, then fewer open orders, fewer known late minutes, lower complete cost and finally input order. With zero orders there is no recommendation or service ratio.
- Additional cost per additional on-time order is (plan total − P01 total) / (plan on-time count − P01 on-time count). Both totals and a strictly positive denominator are required. The ratio may be fractional. It never feeds back into the decision.
- For the first intervention, subtract the cheapest qualifying freight with it from the cheapest feasible plan total without it. This is the break-even capacity charge. Missing feasible references give no threshold. A negative result means the change cannot win at any nonnegative charge. The pickup sensitivity tests −1, 0 and +1 minute on the first listed departure of the first service, omitting invalid times. Each column holds other assumptions fixed.

## Audit the invented three-unit case

[Hand service intervals](flow.md#independent-ledger-for-the-invented-pickup-example) give final completions of 6, 9, 12 with one press and 6, 8, 10 with two. One Standard shipment costs $40 for all three units. One Express shipment costs $100. A second press adds $35 per run. Nothing else is charged.

| Plan | Production | Freight | Packed | Pickup | Projected arrival | Capacity + freight | Due at 15 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| P01 | 1 press | Standard | 12 | 20 | 25 | $0 + $40 = $40 | 10 min late |
| P02 | 1 press | Express | 12 | 13 | 15 | $0 + $100 = $100 | On time |
| P03 | 2 presses | Standard | 10 | 10 | 15 | $35 + $40 = $75 | On time |
| P04 | 2 presses | Express | 10 | 13 | 15 | $35 + $100 = $135 | On time |

Moving the first Standard pickup to 9 excludes P03. P02 now wins. Restore pickup 10 to test the second press charge of $100 − $40 = $60. P02 comes first and wins that tie. [Executable checks](../tests/test_planning.py) cover both sides of the threshold. In Morning surge the two simultaneous orders at minute 20 create a 24-unit batch. Two different freight choices for four orders and three production setups give 3 × 2⁴ = 48 plans. The [late-order trace](flow.md#synthetic-shift-trace) explains PO-509.

## HTTP and input contract

Start the local server from the [README](../README.md). POST one JSON object with `Content-Type: application/json`. For example

```sh
curl -fsS http://127.0.0.1:8000/api/examples/teaching > dist-teaching.json
curl -fsS -H 'Content-Type: application/json' --data-binary @dist-teaching.json http://127.0.0.1:8000/api/compare
```

| Method and route | Meaning |
| --- | --- |
| GET `/`, `/factory` | Server-rendered planner and original rate dashboard |
| GET `/health` | Process readiness and model version |
| GET `/api/schema`, `/api/examples/teaching`, `/api/examples/shift` | Input schema with examples, or one replayable scenario |
| POST `/api/simulate` | Unchanged line with all eligible service assignments |
| POST `/api/compare` | Full comparison including sensitivity and job traces |
| POST `/view?plan=P01&order=0` | HTML for a selected plan and zero-based order. Omit parameters for the default decision. |
| POST `/export/results`, `/export/costs`, `/export/orders`, `/export/memo` | Full JSON, plan CSV, shipment CSV and printable HTML |

The [input schema](../src/factory_twin/inputs.py) rejects extra fields, duplicate object keys and identifiers, invalid references, nonfinite values, overlaps within a schedule and reserved names. Use 1–40 ASCII letters, numbers, spaces, dots, underscores or hyphens, beginning with a letter or digit. Times allow up to three decimal places. Shift length, downtime minutes and schedule boundaries are integers. Pickups must increase strictly. Price fields are integers from 0 to 100,000,000 US cents. JSON input is limited to 64 KiB. Prices, eligibility and departures are entered explicitly.

| Scope | Limits |
| --- | --- |
| Scenario | Version 1, 1–1,440 production minutes, 6 stations, 8 orders, 200 units |
| Station | 12 servers, up to 120 one-minute interruptions, 12 non-overlapping windows |
| Freight | 5 services, 32 pickups each, elapsed inputs no later than 43,200 minutes |
| Search | 4 individual changes plus unchanged, 96 combined plans, 2,400 unit-stage visits over all line variants |
| Service | 2 concurrent simulation requests per web process, 5-second input and worker deadline |

These counts also bound events. A production run has at most one completion per visit plus order releases, two boundaries per outage or speed window and the horizon. Public runs skip minute-history allocation. A slot is reserved before request streaming. Oversize, wrong media, invalid fields, busy and timeout responses use HTTP 413, 415, 422, 429 and 504 respectively. A timed-out process is cancelled. Only the two built-in pages are cached.

Use **Scenario JSON** for reimport. Results contain the normalized inputs, their SHA-256 fingerprint, units, model version, job traces, constraint failures, per-plan changes and assumptions. Hash the UTF-8 bytes of Python `json.dumps(scenario.model_dump(), sort_keys=True, separators=(",", ":"))` after validation. The hash identifies inputs, not a secret or an authentication mechanism. Numerical comparisons use exact production times and integer charges before presentation. JSON trace times are numbers and the interface abbreviates long fractional values. CSV text is escaped for spreadsheet use. Never put secrets into an identifier.
