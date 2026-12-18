# Factory flow model · fifo-2.0

Both public entry points in [multi_stage.py](../src/factory_twin/multi_stage.py) drive the same [event engine](../src/factory_twin/flow.py). The standalone one-machine teaching script keeps its original convention. The planner and multi-stage CLI use this event model.

## Time, identity and handoffs

Times are elapsed minutes from an empty line at zero. The observation horizon H is an integer. Python integers and rational numbers carry times through service and handoffs. Decimal inputs use their decimal representation. For example, ten successive 0.1-minute operations take exactly one minute. Divide and compare before formatting. The API converts job times to numbers for display after production has determined the exact eligible pickup.

- In order mode only the order list creates jobs. All units of an order enter together at its release in [0, H). The job identifier appends a hyphen and a one-based unit number to the unique order ID. Equal release times use input order, then unit number.
- In rate mode minute m adds the active rate to a residual at m, including m = 0. Release its whole part and carry the fractional remainder even across rate changes. A rate of 0.5 releases one unit at minutes 1, 3, 5 and so on. The unissued remainder is outside WIP. Rate jobs use a synthetic order ID per minute. Minute history retains the requested rate in `arrivals`, actual units in `released` and total units in `cumulative_arrivals`. Top-level `arrivals` always counts actual units.
- At each event time finish earned work, transfer units immediately, add releases, then dispatch each station's oldest waiting jobs to the lowest-numbered free servers. Simultaneous transfers sort by upstream station, then server number. A job that finishes one step can start the next immediately.
- At H count completions and transfers. Stop before any new release or start. An unfinished job has a null finish. A queued step has null start and server. An interrupted job remains assigned to its server.
- At each event boundary the engine checks that released units equal waiting units plus assigned units plus completed units. Each step must enter in sequence at its predecessor's finish. Dispatch checks wait time and exclusive server ownership. Each completion requires exactly one earned unit. The final count reconciles against all input releases. There are no rejects.

## Service

Each server at a station uses the same calendar. A process-time window [a, b) overrides the base minutes per unit. A faster-machine experiment changes the base only, so a scheduled six-minute slowdown still takes six minutes per unit. An integer downtime entry d suspends all servers for [d, d+1), overriding any other calendar setting. A completion exactly at d counts. The station resumes existing jobs before using idle servers for waiting jobs.

The service earned over an available interval is its length divided by the current process time. Precompute this cumulative quantity at every change of rate or availability. If a job starts at t, its finish is the earliest instant when cumulative service reaches the value at t plus one. Flat intervals represent downtime. For a three-minute job starting at zero, a nine-minute slowdown from 1 to 3 leaves 4/9 of the job at minute 3. It finishes at 13/3. Scheduled changes never discard work or grant an instant completion.

## Reading the numbers

Peak waiting queue is the largest post-dispatch queue across all events. The final waiting queue is measured at H. WIP adds all units in service, including pauses. History row m includes events in [m, m+1), with the last row also including completions at H. Minute samples can miss a shorter queue peak. Queue observations alone cannot establish that upgrading the busiest-looking station will improve output.

Nominal capacity uses the lowest base rate, servers × 60 / process time. The first station wins a capacity tie. This ignores disruption and initial fill. Realized throughput uses completed units × 60 / H. In the 60-minute, one-release-per-minute example, 19 finish, 40 wait at the press and one remains in service. The earlier simulator counted all 41 as waiting.

The model assumes deterministic service, identical parallel servers, unlimited buffers, no blocking, one routing, zero transfer time and no changeover, scrap or rework. It does not estimate variability. Compare matched reruns before drawing a conclusion about a tested intervention.

## Independent ledger for the invented pickup example

Each cell gives a service interval in minutes. This table assumes all three units are released at zero and no pack-out time.

| Presses | Unit | Cutter | Press | Inspection |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 0–1 | 1–4 | 4–6 |
| 1 | 2 | 1–2 | 4–7 | 7–9 |
| 1 | 3 | 2–3 | 7–10 | 10–12 |
| 2 | 1 | 0–1 | 1–4 | 4–6 |
| 2 | 2 | 1–2 | 2–5 | 6–8 |
| 2 | 3 | 2–3 | 4–7 | 8–10 |

The nominal constraint moves from the press at 20 units/hour to inspection at 30 units/hour. The short batch finishes with no terminal queue in either case. [The flow tests](../tests/test_flow.py) verify every interval and cross-check 144 calendar combinations with an independent eighth-minute counter.

## Synthetic shift trace

For the unmodified Morning surge example, 24 units arrive together at minute 20. Forming stops from 30 to 42 and coating slows from 45 to 75. In the unchanged line, PO-509's last unit is released at 20, waits for cutting (53–56), then visits forming (101–107), coating (109–111) and inspection (111–112.5). Eight minutes of packing make it ready at 120.5. It misses Ground at 120, leaves at 150 and projects delivery at 182, 22 minutes beyond the 160 promise. With faster forming, it is ready at 112.5, catches Ground at 120 and projects delivery at 152. These are simulated departures and arrivals.
