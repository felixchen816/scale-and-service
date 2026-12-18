# Local performance evidence

Measured on 2026-12-18 with an Apple M5 Pro, 48 GiB RAM, macOS 26.5 arm64 (Darwin 25.5.0), CPython 3.12.15. Reproduce from the checkout with the locked environment.

## Supply chain

The final two-client [500-store HTTP tests](release.md#local-image-evidence) ran inside constrained Linux containers. The [pure Python scale benchmark](scale.md#reproduce-the-local-scale-checks) uses a separate workload. Review both before choosing a service size.

## Dispatch board and public-data audits

The measurements below are development snapshots made before the network view, repeated-code check and stock-card inspection were added. HTML and response sizes can change between builds.

Use [the operations benchmark](../scripts/benchmark_operations.py) on macOS or Linux. It requires the development dependencies and makes no external requests.

```sh
.venv/bin/python scripts/benchmark_operations.py --repeats 20
```

| Workload | First ms | Warm median ms | Warm p95 ms | Warm max ms | Response bytes | App peak MiB | Worker peaks MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop HTML | 3.87 | 0.41 | 0.53 | 0.58 | 33,053 | 53.9 | — |
| 14-order board | 101.95 | 1.78 | 2.43 | 2.50 | 17,443 | 53.8 | 45.3 |
| Bundled production observations | 130.54 | 1.28 | 1.99 | 2.46 | 15,421 | 54.0 | 44.9 |
| Bundled delivery records | 272.87 | 110.35 | 134.85 | 134.91 | 1,528,362 | 74.4 | 68.2 |
| 1,000 orders, compact | 269.54 | 164.08 | 170.07 | 175.69 | 1,478,074 | 80.9 | 78.7 |
| 2,000 orders, compact | 366.61 | 259.47 | 264.10 | 271.07 | 2,912,697 | 95.3 | 202.5 |
| 2,000 orders, all details | 393.44 | 288.86 | 301.71 | 305.53 | 10,050,337 | 295.9 | 526.2 |
| Two concurrent 2,000-order compact requests | 386.21 | 279.16 | 295.41 | 301.30 | 2,912,697 each | 96.9 | 204.1 and 202.3 |

Each row starts in a fresh Python process. HTTPX uses the in-process ASGI transport against the FastAPI app with actual AnyIO child processes. Timings cover requests through response body receipt, including validation, simulation or analysis, serialization and worker communication. The first call includes worker startup where applicable. Desktop HTML includes a cache fill on the first request. Warm p95 is the 19th sorted time from 20 further calls. For the simultaneous pair, a sample ends when **both** responses arrive. The script checks successful status, first-result counts and repeated response hashes. Timings exclude fixture preparation, client-side result checks, real network traffic, browser layout and process startup for the app itself.

The desktop sample uses 14 simulated orders with SKU durations derived from the bundled production observations. The audit endpoints read their actual bundled CSVs each time. Production accepts 59 batches. The delivery audit reads 10,324 rows and identifies 7,020 shipments eligible for the delivery rate. The [dispatcher notes](dispatch.md) also give separate model-only timings.

Synthetic runs include 16 SKUs, 32 work centers, 2,496 stop windows, 10,000 priced departures and seven candidate plans. Compact responses carry order details for the requested and selected schedules. The 1,000-order case has 15,024 simulated operation visits. The 2,000-order case reaches both the 30,000-visit and 20,000 order/service limits. Their request bodies are 1,750,705 and 1,913,552 bytes. The paired test submits the same synthetic case twice.

### Memory and launch implications

App memory includes the benchmark client and its first-response checks. Worker readings come from the individual processes after the last timed call. These are separate OS peak resident set sizes over a process lifetime. They can occur at different times and include shared pages. Adding them does not give a measured container peak.

The full 2,000-order result exceeded 10 MB. One worker reached **526.2 MiB** during repeated requests, above a 512 MiB staging budget even before the app. Use compact results for normal planning. Before exposing this workload, measure the target Linux container under repeated and concurrent requests with full details, compact details and the largest allowed history imports. Check memory-limit restarts and slow responses. Set a memory budget or reduce request limits based on those measurements. These timings do not establish hosted capacity.

Two separate diagnostics measure allocations after deleting each result and forcing collection. They exclude HTTP and are outside the latency benchmark.

```sh
.venv/bin/python scripts/benchmark_operations.py --memory-check json --repeats 10
.venv/bin/python scripts/benchmark_operations.py --memory-check dispatch --repeats 4
```

On this machine, serializing a 10,020,000-byte list with standard Python JSON alone raised peak RSS from 47.8 to 134.1 MiB while live traced allocations after collection stayed near 0.1 KiB. Direct full dispatch processing raised peak RSS from 141.6 to 180.2 MiB across four iterations. Python allocations still live after collection ranged from 24.7 to 25.7 KiB above the initial trace baseline. This suggests an allocator contribution. It does not identify all causes of resident memory growth or predict the Linux footprint.

## Teaching lab and standalone factory

```sh
.venv/bin/python scripts/benchmark.py --repeats 20
```

| Workload | Median ms | p95 ms | Max ms | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: |
| Teaching batch | 0.39 | 0.47 | 0.48 | 35.64 |
| Morning surge | 5.24 | 5.39 | 5.42 | 35.44 |
| Public limit exercise | 46.93 | 48.11 | 48.51 | 41.33 |
| Fremont seven-day rate run | 66.48 | 66.92 | 66.99 | 37.14 |

Each row runs in its own local Python process with one warmup, then 20 samples timed with a monotonic performance counter. The p95 is the 19th sorted sample. Peak resident memory is the operating system high-water mark including interpreter, imports and warmup. Timings exclude imports and garbage collection requested between samples.

- The first three rows cover input parsing, validation, the full comparison including sensitivity and JSON serialization. Teaching evaluates 4 plans across 2 lines for 3 units. Morning surge evaluates 48 plans across 3 lines for 38 units.
- The [public limit exercise](../scripts/benchmark.py) pads valid JSON with whitespace to 65,536 bytes. It releases 200 units in 8 simultaneous orders across 4 stations, with 120 downtime minutes and 12 duration overrides per station. Three line configurations give 2,400 unit-stage visits. Five binary freight choices and three fixed orders yield 96 plans. All 200 units finish on the baseline. The measured result serialized to about 632 KiB. A response can be substantially larger than its input.
- The final row measures the standalone factory simulation with 10,080 history rows and six stations. It excludes configuration loading, improvement search, report generation and exports. The run finished 10,491 units with 56 still in process.

Keep the teaching lab per-request caps of 200 units, 2,400 visits, 96 plans and 64 KiB input. The limit exercise already takes about nine times the median time of the shift. Each extra order with two eligible services can double the plan count. The five-second timeout applies to the teaching model. Dispatch and historical endpoints have separate input limits and a 15-second timeout. Check the memory findings above before sizing the service. These figures exclude HTTP, rendering, container overhead and concurrent traffic. They establish neither a worst-case bound nor a hosted latency guarantee. Measure end-to-end p95, timeouts, 429 responses and container memory under concurrent staging load before raising limits.
