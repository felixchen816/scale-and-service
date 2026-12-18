# Reading a batch dispatch decision

`dispatch-1.0` plans the remaining work on whole orders from a dated snapshot. It uses integer UTC seconds and integer hundredths of the selected currency. A quote is the charge for one shipment. The [dispatcher](../src/factory_twin/dispatch.py) consumes the tables after [normalization](../src/factory_twin/operations.py).

## Set up the board

1. Use a single observation time, time zone and currency. Enter the end of the production planning window. Include freight departures and promises as far beyond that window as needed.
2. Enter each outstanding order once. For an unfinished order use its SKU, quantity, release time and first remaining route step. If a batch is already partway through an operation, supply a route for the remaining work and adjust setup. Starting at an ordinary step assumes the entire step remains.
3. For packed inventory, supply its ready timestamp. This skips production and packing. A future ready time is a forecast held fixed across all plans.
4. Define the shared stations and routing steps. Include shift breaks, nights and maintenance as unavailable windows. Stations are otherwise open continuously. Closures apply to all servers at the station.
5. Supply a separate quote for each lane, service and departure, with booking cutoff, transit time and charge. Omit unapproved services. All orders on a lane can use every quoted service on that lane.
6. Review the requested plan, the proposed alternative and exceptions. Confirm quotes, material availability, overtime and pickup availability with the responsible teams before acting.

## How the schedules work

Each order is one indivisible lot. A single server performs an entire step. Work required in seconds equals `ceil(setup_seconds + quantity × unit_seconds)`. Decimal per-unit times retain up to three fractional places. Round up once per batch operation. For example, 7 units at 0.333 seconds each plus 2 seconds of setup occupy the server for 5 available seconds.

A whole lot transfers immediately at completion. Different SKUs can share stations, follow different sequences or revisit a station. A parallel server increases the number of simultaneous lots. It cannot accelerate a single operation already underway. The model assumes unlimited waiting space, all required material available at release, identical servers, fixed setup per lot, no scrap and no sequence-dependent changeovers.

At each release, completion or reopening, the engine registers all events at that timestamp before assigning work. FIFO chooses the oldest station-ready time. The first step of a backlog uses its original release for priority. No service is credited before the snapshot. Earliest due date (EDD) chooses the earliest promise among waiting lots and breaks ties by FIFO. Remaining ties use input row order. The lowest free server number takes the next lot. A newly urgent order cannot interrupt work already assigned.

A closure includes its start and excludes its end. Finishing exactly when a closure starts counts. Work in progress holds its server through a closure and resumes afterward. The engine converts timestamps to cumulative available seconds and finds the first time the full service requirement is earned. At the horizon it counts earned completions and transfers without starting more work. Other operations retain their queue position or server assignment with a blank finish and their credited seconds.

Packing adds a fixed delay after the final step and can extend beyond the production horizon. There is no shared packing resource. Fixed-ready timestamps and freight projections can also extend beyond the horizon. An unfinished production lot stays pending and receives no shipping charge estimate.

## Pickup and cost rules

The earliest qualifying time equals `max(snapshot, packed time) + safety buffer`. A pickup qualifies when its cutoff is at or after this time. Slack is the remaining number of seconds to that cutoff after the buffer. Zero slack qualifies with no margin. Delivery exactly at the promise is on time.

Each service uses its earliest qualifying departure. A later departure can have an earlier booking cutoff, so the engine selects by departure after checking cutoff eligibility. The inspector reports the preceding missed cutoff when present. A missing usable departure is unserved. A shipment cannot be split and does not compete for truck capacity. Quotes and delivery times assume no additional fees, customs processing or transit disruptions.

The engine compares these alternatives in order.

- **Requested** uses FIFO and the requested service even if unavailable. A missing service preference defaults to the cheapest usable service, even if late.
- **FIFO** keeps the production schedule and reselects freight.
- **Earliest due** changes lot priorities and reselects freight.
- Each paid alternative repeats FIFO and EDD separately with the stated total number of servers at one station. All other inputs stay fixed. Capacity charges apply once per plan, even when several lots benefit.

For each tested schedule, a service meeting the promise wins over a late service. Minimize known lateness, then price. Equal service and price preserve the requested carrier service if possible, then prefer earlier arrival and sort by service identifier. Each order can be priced separately because there is no shared freight constraint. No freight combinations need to be sampled.

Among schedules, maximize orders on time, minimize open orders, minimize total known late seconds, then minimize known freight plus incremental capacity charges. Exact ties keep the earlier plan in the list. When every order meets its promise this picks the lowest cost among the tested plans. Otherwise the result is the nearest alternative and the feasibility flag is false. The search does not exhaust all possible operation sequences, capacity bundles or departure deferrals.

**Open orders** include pending and unserved orders. Their unknown freight is excluded from known charges, and the overall plan total stays blank. Missing deliveries cannot earn an on-time count. The cost comparison omits existing fixed manufacturing costs, labor premiums beyond the intervention price and late penalties.

## Why four seconds change the example

The bundled December 16, 2026 board uses simulated orders and USD quotes. It estimates bottling durations from median historical seconds per unit and assumes uninterrupted station availability. The following times are local to Los Angeles.

With earliest-due sequencing, WO-4626 starts bottling at 09:26:28. Its 195 units at 11.873 seconds each take 2,316 seconds after rounding up. The machine finishes at 10:05:04. Packing adds 15 minutes. A ten-minute safety buffer puts its qualifying time at 10:30:04, four seconds past the Ground cutoff. The next Ground pickup projects a 17:30 delivery against a 16:00 promise. Direct projects 14:30 for $199 instead of Ground's $84.

The requested plan delivers 11 of 14 orders on time for $921 in the simulation. Earliest due with this one freight change projects 14 of 14 for $1,036. A second bottling server costs $310 per run and restores all 14 for $1,231 including freight. At a nine-minute buffer, earliest due can also use Ground for WO-4626 and projects 14 of 14 for $921.

This is a sensitivity check. A historical median offers no assurance of second-level accuracy. Review process variability and confirm the carrier cutoff before reducing any operating buffer.

## Reconcile a result

- A trace lists each reached operation, station-ready time, server, start, finish, required seconds and earned seconds. Fixed-ready orders have an empty trace.
- Finished units combine units produced in this run and units tied to a supplied packed time, including fixed forecasts. The separate `produced_units` and `fixed_units` distinguish these sources. Production WIP counts units still waiting or assigned, including paused service.
- Peak queue and final queue count waiting lots after assignments. In-service counts assigned lots. Station WIP counts units. Work demand includes all remaining operations, even those a lot may never reach before the horizon.
- Available station seconds equal open seconds multiplied by servers. Utilization divides credited busy seconds by available seconds. If the calendar has no open time the displayed fraction is zero. Compare demand against available seconds to identify overload. A large queue alone does not establish that an upgrade improves deliveries.
- Every event checks unit conservation. Completion requires the assigned server and enough available seconds. The final state reconciles lot quantities, missing releases and capacity. These checks cover arithmetic consistency. Validate operating assumptions against independent observations before relying on any projection.

## Executable checks and scale

Run from the checkout after syncing dependencies.

```sh
.venv/bin/python -m pytest -q tests/test_dispatch.py
PYTHONPATH=src .venv/bin/python tests/test_dispatch.py 1000
PYTHONPATH=src .venv/bin/python tests/test_dispatch.py 2000
```

Measured locally on an Apple M5 Pro, 48 GiB RAM, macOS 26.5 arm64, CPython 3.12.15. Each row uses a fresh process, one warmup, then 20 timed calls to `dispatch`. p95 is the 19th sorted wall time. Peak resident memory includes interpreter, data and warmup. These measurements exclude import parsing, HTTP, serialization and browser rendering.

| Orders | Operation visits across six schedules | Order and service pairs | Median ms | p95 ms | Max ms | Peak RSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 15,024 | 10,000 | 87.78 | 91.38 | 95.18 | 36.09 |
| 2,000 | 30,000 | 20,000 | 167.17 | 172.83 | 173.97 | 45.44 |

The [synthetic benchmark](../tests/test_dispatch.py) uses 16 SKUs, 32 stations, 2,496 closures, 10,000 quotes on one lane and two alternative server changes. The seven plans reuse the FIFO schedule for requested freight. These local runs exercise bounded workloads and provide no hosted latency guarantee.
