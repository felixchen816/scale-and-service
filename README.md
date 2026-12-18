# Scale & Service

**How far can a chain grow before its supply network stops keeping up?** Compare delivery intervals, truck sharing, production limits, store stockouts and inventory-adjusted cost per filled case. Use the separate dispatch board to sequence a factory shift against carrier cutoffs.

![Replenishment comparison for a simulated beverage network](docs/screenshots/network.png)

## Company evidence and research

Open the [six-company comparison](http://127.0.0.1:8000/companies) after starting the app. Download annual figures and switch expense definitions before interpreting the change. See [filing sources and methods](docs/companies.md).

Read [Who Bears a Shortfall?](research/who-bears-a-shortfall.pdf) and explore the [Walmart M5 replay](research/m5/explorer.html) and the [40-store audit](research/explorer.html). The [economics replication guide](research/ECONOMICS.md) distinguishes issuer reports, observed shipment dates, two sales panels and simulated operating choices.

## Run locally

Use Python 3.12 and uv (tested with 0.13.5). In the project root run

```sh
uv sync --locked --python 3.12 --no-editable
.venv/bin/python -m uvicorn factory_twin.web:app --app-dir src --host 127.0.0.1 --port 8000 --no-access-log
```

Open [Supply chain](http://127.0.0.1:8000/), [Factory dispatch](http://127.0.0.1:8000/#dispatch), [Teaching lab](http://127.0.0.1:8000/lab) or [Factory only](http://127.0.0.1:8000/factory). Stop the server with Ctrl+C. The source path keeps local edits visible on restart. To refresh the separately installed wheel after edits, add `--reinstall-package factory-twin` to the sync command. For development without uv, create a Python 3.12 virtual environment and install `requirements-dev.txt`. Only the uv command uses the lockfile.

The browser uses local CSS, SVG and JavaScript. Python processes scenarios in memory on the same origin. There are no accounts, analytics, external APIs or databases. No scenario bodies go to application logs or disk. Recent edits live in the current tab. Downloads include the entered identifiers and values, so store them appropriately. Use authorized, minimized data and keep the server bound to loopback.

## One-minute chain demo

1. Start with **Beverage shops**. At 120 stores, the cheapest tested policy above 98% fill pools deliveries every three days. It costs **$14.95 per filled case**. The aggregate 99.80% fill hides a one-case shortage at 54 stores. Select Store-0003 to see [when stock hits zero](docs/screenshots/stock-card.png).
2. Set **Minimum fill** to 100 and click **Compare**. Deliveries every two days now win at $15.03 per filled case, with no shortage. Open **Reconcile** to see how drawing down starting inventory affects cost.
3. Choose **Try 150% demand**. The closest option leaves 6,229 cases unfilled. Click **Test capacity** and **Test increase** with 50% extra daily capacity at $250 per distribution center (DC) per day. The [expanded plan](docs/screenshots/expansion.png) fills those 6,229 cases for $89,075.27 more in adjusted costs. It needs at least **$14.31 per additional case** in revenue available to cover modeled costs.
4. Choose **Recorded footwear sales** for a [40-store replay](docs/screenshots/retail.png). Export the inputs as Excel or JSON to inspect every assumption and run the same comparison again.

The beverage, restaurant and supermarket examples are fictional. They represent different order volumes, truck sizes, drop costs and delivery lead times. No named chain supplied prices, policies or performance figures. All example costs and savings are simulations.

## Use your own data

- **Supply chain** → **Import or edit network** → **New empty network**. Load depots, production by SKU, lanes and stores. Enter daily demand or override individual dates. The [scale model](docs/scale.md) explains every field, calculation and limit. Only combine products with comparable case volumes on compatible lanes.
- **Factory dispatch** → **Import or edit data** → **New empty plan**. For packed stock, enter orders with ready times and dated quotes. For unfinished work, add routes, stations, remaining steps and closures. Use actuals to check the original requested plan after execution. See the [dispatch guide](docs/dispatch.md) and [operating walkthrough](docs/operations.md).
- Start with an exported [Excel workbook](docs/workbooks.md), reload versioned JSON, or map your CSV, TSV or plain Excel sheet by column. The editor keeps uncommitted changes separate from validated results. **Export before refreshing the page.**
- Review the [station schedule](docs/screenshots/schedule.png), download a production sequence, carrier manifest, truck loads or a store stock card. The app produces forecasts and files. It cannot reserve inventory, release work to a production system or book transport.

## What comes from actual records?

| Source | Used for | Important limit |
| --- | --- | --- |
| [Retail sales and inventory](docs/retail-source.md) | 40 stores × 3 footwear SKUs × 14 days. The replay starts with 956 reported units and compares fulfillment against 833 recorded gross sales. | December 10 balances stand in for December 11 opening stock. Recorded sales can understate demand during stockouts. Prices and distribution are simulated. |
| [Bottling history](docs/production-source.md) | 59 production windows. Review observed median and P90 seconds per unit and test them on matching station/SKU routes. | Includes stops. A median-rate projection can miss a cutoff by far more than a few seconds. |
| [USAID shipment history](docs/delivery-source.md) | 10,324 item lines consolidated into 7,030 shipment IDs. The audit compares delivery against the recorded schedule and counts known freight once. | Dates may be revised. The records do not supply pickup quotes or link to the production history. |

These sources remain separate. Keep [dataset attribution and licenses](src/factory_twin/fixtures/sources.md) with copies.

## How scale changes the decision

The **Stores** control adds or removes simulated stores with the same mix rules. It keeps distribution centers and their production limits fixed. **Demand** scales volume within the same stores. Resizing is disabled after editing network tables so generated outlets cannot silently replace imported stores.

With the original beverage assumptions at a 98% minimum fill, 60 stores cost $16.15 per filled case and 120 cost $14.95. At 180 stores no tested policy meets the target. The nearest fills 86.54% at $16.09. More demand spreads overhead across more cases until the capacity constraint becomes expensive. The ledger shows the cases and stores behind each percentage.

**Design tradeoff.** A chain planner needs to compare inventory and transport for hundreds of stores. A shift planner needs second-level timing and machine queues. The network simulation uses daily capacity per DC and SKU. The dispatch board uses explicit lots and dated pickups. They run independently. Verify each day's proposed production against a real shift calendar before relying on its shipment plan. The model assumes known demand, unlimited available truck trips and fixed transit times. It excludes routing optimization, shelf life and lost margin.

## One-minute teaching lab demo

Open [the lab](http://127.0.0.1:8000/lab) for the original per-unit hand calculation.

![Teaching case with four production and shipping combinations](docs/screenshots/laptop.png)

1. **0–15 seconds** – The press line opens with three units due at minute 15. Select the first row. The last inspection finishes at 12, too late for Standard at 10. Standard leaves at 20 and arrives at 25.
2. **15–30 seconds** – Select the best row. The second press moves the constraint to inspection. The last unit finishes at 10 and catches Standard exactly. The $35 capacity charge plus $40 freight beats one press and Express at $100 by $25. Both choices arrive on time.
3. **30–45 seconds** – Click **Try 1 min earlier**. Both lines miss Standard at 9. One press plus Express wins at $100. Select **Reset** to restore the minute 10 pickup, enter 60 for the add-on and click **Run comparison**. Both feasible alternatives now cost $100. Input order breaks the tie.
4. **45–60 seconds** – Choose **Export → Scenario JSON**, reload, then **Import** the file. The result repeats. The decision memo opens in a print-ready tab.

The $25 difference compares two feasible simulations. Spending $75 also costs $35 more than the late $40 baseline. Those answer different questions.

## Try a disrupted shift

Switch the scenario menu to **Morning surge**. Select the baseline P01 and choose **PO-509** in the timeline. After the demand surge, forming outage and coating slowdown, the last unit is packed at 120.5. It misses Ground by half a minute and arrives 22 minutes late. Inspect the trace and compare with P37. That plan changes forming to 4.5 minutes per unit and uses Direct for PO-508 only. All four projected deliveries meet their deadlines for $389 including $52 in capacity charges.

- [Open the shift screenshot](docs/screenshots/shift.png) or import the [shift JSON](src/factory_twin/fixtures/shift.json). The [teaching JSON](src/factory_twin/fixtures/teaching.json) restores the original case.
- **Edit scenario** changes machines, schedules, orders, eligible services, pickup times and alternative capacity quotes. The quick charge is in dollars per run. The full editor uses cents. **Clone** makes a named copy in the current tab. **Undo** discards a pending quick edit or returns to a previous run, up to 12 runs. **Reset** reloads the selected built-in example, defaulting to Press line for custom copies.
- The upper decision stays fixed while inspecting a row. The timeline, line diagram, ledger, charge breakdown and differences below follow the selection. Expand **All baseline inputs** or **Timeline table** for numbers. Scroll the table for additional plans.
- Use **Scenario JSON** for replay and **Results JSON** for the complete audit record. CSV exports separate order charges and plan totals. Print the memo on A4 with browser headers and footers off. Long identifiers can be abbreviated in print.

## Teaching model search limits

[The flow engine](docs/flow.md) accounts for each job's earned service in exact rational minutes. [The decision model](docs/planning.md) evaluates each allowed line once, then enumerates all eligible freight assignments. The interface and exports consume the same Python result.

**Why cap the search at 96 plans?** Each additional order with two eligible services doubles the combinations. A small exhaustive search lets a planner inspect every quote, excluded choice and tie. The cost is a strict input limit. Oversized cases are rejected before simulation. The result is best among tested plans, with one listed capacity change at most. The model omits shared transport capacity, random transit, scrap and rework.

## Factory-only workflow

```sh
.venv/bin/python examples/run_simple_line.py --output-dir dist/factory
.venv/bin/python examples/run_simple_line.py --multi-stage-config examples/tesla_fremont_dynamic_scenario.json --output-dir dist/disruption
```

Open `factory_dashboard.html` in the output directory. CSV histories, SVG charts, Markdown reports and JSON metrics are generated alongside it. Without `--output-dir` the demo retains its original root output paths. Choose a new directory to preserve previous reports.

The [factory guide](docs/factory.md) traces the rate-based JSON through the model, recommendation and exports. The original one-machine classroom comparison retains its versioned minute-zero convention. Multi-stage FIFO now separates waiting from work in service, preserves schedules in interventions and excludes changed demand from the productivity ranking. Legacy improvement scores are abstract points. The [Fremont example](docs/tesla_fremont_model3y_case_study.md) is a calibration to a published capacity assumption, with synthetic processing times and no independent predictive validation.

## Verify and release

```sh
.venv/bin/python scripts/verify_project.py
.venv/bin/playwright install chromium
.venv/bin/python scripts/check_browser.py
.venv/bin/python scripts/check_operations.py
.venv/bin/python scripts/benchmark_operations.py --repeats 20
.venv/bin/python scripts/benchmark.py --repeats 20
docker build -t factory-twin:local .
STRESS=1 NETWORK_STRESS=1 sh scripts/smoke_image.sh factory-twin:local
```

To use an installed Google Chrome, skip the browser installation and run `.venv/bin/python scripts/check_browser.py --channel chrome`. Add `--screenshots docs/screenshots` to refresh the screenshots.

See [test evidence](docs/verification.md), [local benchmarks](docs/benchmarks.md), [the operations API](docs/operations.md), [the teaching contract](docs/planning.md) and [the release runbook](docs/release.md). CI tests the application and image without publishing. Private staging on Cloud Run requires separate authorization for the registry, account, budget and deployment.
