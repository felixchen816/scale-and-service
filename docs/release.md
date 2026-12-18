# Release runbook for version 3

The release target is a **private Google Cloud Run service**, pending authorization. The commands in this guide install, check and run the project locally. Dependency installation, browser installation and image builds may download public packages. No credentials, uploads or hosted resources are required for local use. The [CI workflow](../.github/workflows/verify.yml) has read-only repository access and no publishing step.

## Local verification

Use Python 3.12, uv 0.13.5, Docker Engine 25+ and BuildKit. Start at the repository root in a reviewed checkout. The verifier writes reports to a temporary directory. If running the legacy demo separately, pass `--output-dir` to preserve existing reports.

```sh
uv sync --locked --python 3.12 --no-editable --reinstall-package factory-twin
.venv/bin/python -I -c 'from factory_twin.web import app'
.venv/bin/python scripts/prepare_deliveries.py --check
.venv/bin/python scripts/verify_project.py
.venv/bin/playwright install chromium
.venv/bin/python scripts/check_browser.py
.venv/bin/python scripts/check_operations.py
.venv/bin/python scripts/benchmark_operations.py --repeats 20
```

On a minimal Linux runner install Chromium with `--with-deps` as in CI. The browser scripts start local servers. The operations benchmark measures response times and memory in local ASGI calls, including process workers. Compare its compact and full dispatch responses, simultaneous requests and both historical datasets. Keep the results separate from the [batch scheduler timings](dispatch.md) and [teaching model timings](benchmarks.md).

To inspect the installed wheel at [localhost](http://127.0.0.1:8000), run this command and use Ctrl+C to stop.

```sh
.venv/bin/python -I -m uvicorn factory_twin.web:app --host 127.0.0.1 --port 8000 --no-access-log
```

## Build and smoke-test locally

The [Dockerfile](../Dockerfile) pins the Python and uv images by digest and installs the package without development dependencies. Review those pins, the build backend and `uv.lock` for every candidate. Verify the wheel includes local styles, scripts, templates, all example files and [data credits](../src/factory_twin/fixtures/sources.md). The default container port is 8000. Only `PORT` appears in [the example environment](../.env.example).

```sh
docker build --tag factory-twin:local .
STRESS=1 NETWORK_STRESS=1 sh scripts/smoke_image.sh factory-twin:local
docker image inspect --format '{{.Architecture}} {{.Config.User}} {{.Id}}' factory-twin:local
```

Cloud Run requires [Linux x86-64 and the injected PORT](https://docs.cloud.google.com/run/docs/container-contract). On Apple Silicon build and test the staging architecture separately. Emulation can change timings.

```sh
docker buildx build --platform linux/amd64 --load -t factory-twin:amd64 .
DOCKER_DEFAULT_PLATFORM=linux/amd64 STRESS=1 NETWORK_STRESS=1 sh scripts/smoke_image.sh factory-twin:amd64
docker image inspect --format '{{.Architecture}} {{.Config.User}} {{.Id}}' factory-twin:amd64
```

The [smoke script](../scripts/smoke_image.sh) runs with a read-only filesystem, no external network, no host port, 1 CPU and 512 MiB. It checks the non-root user, overridden port, image health probe, pages, example history totals, source credits, Excel export and import, recomputed plan equality and teaching cutoff change. It stops its temporary container on exit.

### Local image evidence

On December 18, 2026, both local images passed as UID/GID 10001, with health checks, static assets, all four networks, stock cards, capacity expansion, both history analyses, workbook round trips, JSON replay and teaching acceptance. Apple M5 Pro, 48 GiB RAM, macOS 26.5, Docker 29.9.2, Python 3.12. The IDs below are local image identifiers. Use the actual registry digest after an authorized push.

| Platform | Teaching median / p95 / max ms | 500-store median / max ms | Peak MiB | Local image ID |
| --- | --- | --- | ---: | --- |
| arm64 native | 181.21 / 212.32 / 212.46 | 773.31 / 792.92 | 211.30 | `sha256:8c2488fd833afaa1bcb5c8a0cc451236adff86af970642d239edc7a7502ab692` |
| amd64 emulated | 298.38 / 312.67 / 379.09 | 1651.12 / 1756.26 | 269.91 | `sha256:739e6c008d77f0a9373671e4adecf85f9a530e0c0539e7d9397e0da6b5c00c79` |

`NETWORK_STRESS=1` runs one warmup pair and six measured pairs of simultaneous requests. Each client reads the complete response, including JSON parsing. All runs agreed on the three-day pooled plan with 798,402 of 802,625 cases filled and $17,014,450.90 adjusted simulated cost. These measurements cover the example network. [The larger full dispatch benchmark](benchmarks.md) exceeded 512 MiB on macOS. Use a larger initial staging memory budget and profile the largest concurrent inputs before admitting operational data.

The optional `STRESS=1` workload exercises the **teaching comparison API** with two clients inside the container. Each request sends 64 KiB and evaluates 96 plans. It times 20 responses after two warm-ups, including client parsing. The p95 is the 19th sorted value. Peak cgroup memory, where available, covers the container lifetime including earlier operations checks, client processes and page cache. Measure large dispatch, spreadsheet and history requests separately before any increase to the application limits.

## Contracts and input limits

Version 3 is the application release. Network JSON uses version 1. Dispatch JSON uses version 2. Teaching scenarios use version 1. Check the current [operations schema](http://127.0.0.1:8000/api/ops/schema) and [teaching schema](http://127.0.0.1:8000/api/schema) after starting the local app.

| Surface | Enforced limit |
| --- | --- |
| Operational requests | 8 MiB UTF-8 JSON. One snapshot, time zone and currency. Up to 93 elapsed days of production. |
| Network | 1–90 days, 100 DCs, 2,000 supply rows, 500 lanes, 5,000 store/SKU pairs, 25,000 overrides, 60,000 combined outlet and supply row-days and 8 MiB of projected repeated codes. |
| Dispatch tables | 2,000 orders, 5,000 route rows, 32 stations, 2,500 closure windows, 10,000 quotes, 2 optional server changes and 2,000 actuals. |
| Scheduling | Up to 50 steps per SKU, 128 servers per station, 24 services per lane, 30,000 simulated operation visits and 20,000 order/service matches. |
| Historical analysis | Up to 25,000 mapped rows per request. Delivery counts collapse repeated shipment IDs. |
| [Excel](workbooks.md) | 4 MiB compressed, 24 MiB expanded, 16 sheets and 200,000 cells in total. Only plain values. |
| Teaching lab | 64 KiB JSON, 1,440 production minutes, 6 stations, 8 orders, 200 units, 2,400 unit-stage visits, 5 services, 4 changes and 96 plans. |
| Factory dashboard | Read-only bundled rate example. Seven-day calibration runs stay in the CLI. |

Use one Uvicorn worker. Two simultaneous POST jobs share the same slots across operational and teaching requests. Reading and processing have a 15-second deadline for operations and 5 seconds for the teaching model. Monitor 413 for oversized bodies, 415 for incorrect JSON media type, 422 for rejected data, 429 for saturation, 503 for repeated worker loss and 504 for timeouts. A lost worker is retried once within the existing slot and time budget. Request limits do not bound response size. Prefer compact dispatch responses in the browser.

## Privacy and cost controls

- Start with the fictional store network and [retail replay](retail-source.md), then the dispatch orders and public histories. The [production extract](production-source.md) and [shipment records](delivery-source.md) come from independent sources. Preserve all license notices, the exact USAID CSV and attribution whenever packaging the release. Review permissions before sharing transformed data.
- The server receives submitted inputs, including entire uploaded workbooks. Use de-identified extracts and remove unrelated tabs before import. Avoid personal or confidential details in identifiers, sheet names and filenames. Warn reviewers that local downloads contain their mapped values. Disable request and response body capture in proxies, logs, traces and error collection. The image disables Uvicorn access logging. Platform logs may retain request URLs, sheet names from query strings and client addresses. Confirm access controls and retention.
- Confirm explicit authorization for registry pushes, deployment, account creation, paid resources and any public exposure. Establish the project, region, billing owner and approved spending target first. Use an existing private Artifact Registry repository, authorized deployment identity and separate runtime identity without project roles. The app needs no API keys, external services or database.
- Configure [budget notifications](https://docs.cloud.google.com/billing/docs/how-to/budgets) at 50%, 80% and 100% of the approved budget. Alerts alone cannot stop spending. Set minimum instances to zero, service maximum to one and request-based CPU allocation. [Short spikes can exceed the instance target](https://docs.cloud.google.com/run/docs/configuring/max-instances). Review logs, egress and retained images daily during launch. Preserve the last known good digest and service configuration.
- Keep IAM invocation checks enabled. The app has no user accounts or per-client quota. Before any separately authorized public launch add a rate-limiting gateway, prevent direct bypass and enforce body limits by endpoint. As a starting point test 10 analysis requests per minute per client with a burst of two. Adjust only after measuring load and reviewing cost.

## Private staging after authorization

1. Confirm the reviewed source revision matches the local amd64 candidate. Record the serving revision, image digest, environment and configuration if the service already exists. Confirm no anonymous or broad invoker grant at project or service level.
2. **First external step after approval** is to tag the tested amd64 image for the authorized private Artifact Registry repository using the reviewed commit ID, then push that one tag. Use the [registry digest lookup](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-container-images#artifact-registry) and reconcile the digest with the push output.
3. Deploy that digest to a dedicated staging service with IAM checks enabled and anonymous access disabled. Use a candidate tag, port 8000, 1 CPU, 2 GiB memory, concurrency two, minimum zero and service maximum one instance. Set the request timeout to 30 seconds to leave room above the worker deadline. Configure [HTTP startup and liveness probes](https://docs.cloud.google.com/sdk/gcloud/reference/run/deploy) on `/health` with 3-second timeouts. Start with six startup attempts 5 seconds apart and three liveness attempts 30 seconds apart.
4. Verify the revision through the [authenticated Cloud Run proxy](https://docs.cloud.google.com/sdk/gcloud/reference/run/services/proxy) targeting the candidate tag. Record its revision, digest, region, test time and any exceptions. Promotion and public access require separate approval.

### Staging checklist

- [ ] Verify unauthenticated access is denied. Through the proxy check `GET /health`, page assets, workspace schema and keyboard operation on laptop and mobile layouts.
- [ ] At `/`, verify the 120-store beverage case. Increase minimum fill from 98% to 100% and check for the switch from three days to two. Repeat the capacity and workbook checks.
- [ ] At `/#dispatch`, verify the simulated dispatch example. With a 10-minute buffer the selected plan projects 14 on time for $1,036. At 9 minutes it projects 14 for $921. Inspect WO-4626's cutoff and packing time. Confirm [these projections](dispatch.md) remain labeled as simulations.
- [ ] Verify 59 production windows. Confirm 798 late deliveries among 7,020 eligible historical shipments at December 31, 2015. Check an earlier cutoff, unpriced freight, missing values and the attribution on each history view.
- [ ] Export the operational workspace to Excel and JSON. Reimport each and compare normalized decisions. Check the manifest, schedule and observed-vs-planned results. Check a malformed workbook, invalid date, oversized body and simultaneous requests.
- [ ] At `/lab` reproduce the four teaching alternatives and the simulated $75 to $100 cutoff change. Import the disrupted shift, inspect a trace and print the memo. At `/factory` verify waiting queues and improvement options.
- [ ] Inspect cold start, response sizes, memory, timeout and saturation behavior. Confirm submitted values do not appear in logs. Stop the local proxy after testing.

## Promotion, monitoring and rollback

Use the tested digest for any approved production deployment. Keep staging separate. For an existing service deploy the candidate with zero traffic and verify through the tagged proxy. On the first deployment keep access private. After approval, assign traffic to the verified revision and confirm the serving digest.

Immediately repeat the health, supply chain, dispatch, history, teaching and export checks through the untagged proxy. Check [Cloud Run metrics](https://docs.cloud.google.com/run/docs/monitoring) for 15 minutes and again after an hour. Suggested initial alerts include repeated 5xx responses, frequent 429s, p95 request latency above 3 seconds for 5 minutes, memory above 80% or probe restarts. Roll back on a wrong decision, a failed smoke test or sustained errors. For privacy incidents disable access and notify the responsible owner.

To roll back, [route 100% of traffic](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration) to the recorded previous revision. Routing changes take time. Verify the serving digest and repeat post-release checks. If that revision is gone, redeploy its saved digest and configuration before switching traffic. If there is no known good version, keep the service inaccessible until a corrected build passes staging.
