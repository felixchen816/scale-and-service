#!/bin/sh
# Run against a local image only. No external network or host port required.
set -eu
image=${1:-factory-twin:local}
id=$(docker run --pull=never --detach --rm --read-only --network=none \
    --cap-drop=ALL --security-opt=no-new-privileges --pids-limit=64 \
    --memory=512m --cpus=1 --tmpfs /tmp:size=32m,nosuid,nodev \
    --env PORT=8080 "$image")
trap 'docker stop --time 5 "$id" >/dev/null 2>&1 || true' EXIT
trap 'exit 1' INT TERM

for i in $(seq 1 45); do
    status=$(docker inspect --format '{{.State.Health.Status}}' "$id")
    if [ "$status" = healthy ]; then break; fi
    sleep 1
done
if [ "$status" != healthy ]; then
    docker logs --tail 20 "$id" >&2
    echo "Container failed its health check." >&2
    exit 1
fi

docker exec -i "$id" python - <<'PY'
import json
import os
from html.parser import HTMLParser
from importlib.resources import files
from urllib.request import Request, urlopen


def fetch(path, data=None):
    mime = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            if data and data.startswith(b"PK") else "application/json")
    request = Request("http://127.0.0.1:8080" + path, data=data,
                      headers={"Content-Type": mime})
    with urlopen(request, timeout=20) as response:
        assert response.status == 200
        return response.read()


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "img"} and "src" in attrs:
            path = attrs["src"]
        elif tag == "link" and attrs.get("rel") == "stylesheet":
            path = attrs["href"]
        else:
            return
        assert path.startswith("/static/") and fetch(path)
        self.tags.add(tag)


def ops(task, data):
    payload = data if isinstance(data, bytes) else json.dumps(data).encode()
    return json.loads(fetch("/api/ops/" + task, payload))


assert os.geteuid() != 0
package = files("factory_twin")
for fixture in ("sources.md", "factory.json", "dispatch.json", "teaching.json", "shift.json",
                "production.csv", "deliveries.csv", "retail.csv", "opening_stock.csv"):
    assert package.joinpath("fixtures", fixture).is_file(), fixture
# Imported ES modules have no script tags in the HTML. Check the actual wheel and static mount.
scripts = {p.name for p in package.joinpath("static").iterdir() if p.name.endswith(".js")}
assert {"app.js", "workspace.js", "imports.js", "history.js", "schedule.js", "network.js"} <= scripts
for asset in scripts:
    content = package.joinpath("static", asset).read_bytes()
    assert content and fetch("/static/" + asset) == content, asset
health = json.loads(fetch("/health"))
assert health["status"] == "ok"
for path in ("/", "/lab"):
    assets = Assets()
    assets.feed(fetch(path).decode())
    assert {"script", "link"}.issubset(assets.tags)
assert b"Scale &amp; Service" in fetch("/factory")
assert ops("production", {})["overall"]["accepted"] == 59
history = ops("deliveries", {})["overall"]
assert (history["shipments"], history["eligible"], history["late"]) == (7030, 7020, 798)
plan = json.loads(fetch("/api/ops/schema"))["example"]
before = ops("dispatch", plan)
book = fetch("/api/ops/workbook", json.dumps(plan).encode())
assert ops("sheet?sheet=orders", book)["rows"][1][0] == plan["orders"][0]["id"]
after = ops("dispatch", ops("read-plan", book))
assert before["plans"] == after["plans"] and before["best_id"] == after["best_id"]
print("Image passed both historical datasets and a dispatch workbook roundtrip.")

for preset, stores in (("tea", 120), ("kitchen", 240), ("retail", 500), ("sales", 40)):
    network = json.loads(fetch("/api/ops/networks/" + preset))
    assert len({s["outlet"] for s in network["outlets"]}) == stores
    result = ops("network", network)
    assert result["selected"] == result["best_id"]
    assert len(result["timeline"]) == network["days"]
    for policy in result["plans"]:
        assert policy["demand"] == policy["filled"] + policy["lost"]
        assert policy["adjusted_total_cents"] == (
            policy["total_cents"] + policy["inventory_adjustment_cents"]
        )
    if preset == "sales":
        assert all(p["demand"] == 833 for p in result["plans"])
    if preset == "tea":
        restored = ops("network-json", network)
        book = fetch("/api/ops/network-workbook", json.dumps(restored).encode())
        rerun = ops("network?selected=daily", ops("read-network", book))
        assert rerun["selected"] == "daily" and rerun["plans"] == result["plans"]
        assert rerun["best_id"] == result["best_id"]
        focus = result["stockouts"][0]
        card = ops("stock-card?selected=" + result["best_id"],
                   {**restored, "outlet": focus["outlet"], "sku": focus["sku"]})
        assert len(card["rows"]) == 21
        growth = ops("expansion", {"data": {**restored, "scale_pct": 150, "target_pct": 100},
                                   "added_pct": 50, "daily_cost": 250})
        assert growth["incremental_filled"] == 6229 and growth["break_even_cents"] == 1431
print("Image passed four store networks and the network JSON and Excel roundtrip.")

example = json.loads(fetch("/api/examples/teaching"))


def compare():
    payload = json.dumps(example).encode()
    result = json.loads(fetch("/api/compare", payload))
    assert result["model_version"] == health["model"]
    assert len(result["plans"]) == 4
    assert result["best_id"] in {plan["id"] for plan in result["plans"]}
    assert result == json.loads(fetch("/export/results", payload))
    assert result["fingerprint"].encode() in fetch("/export/costs", payload)
    assert fetch("/export/memo", payload)
    return result["best_id"]


first = compare()
example["services"][0]["pickups"][0] -= 1
assert compare() != first
print("Image passed health, non-root, page, assets, comparison, export and cutoff checks.")
PY

# Optional bounded load check. Reuse the same synthetic case as the host benchmark.
if [ "${STRESS:-0}" = 1 ]; then
    .venv/bin/python -c 'from scripts.benchmark import stress; import sys; sys.stdout.buffer.write(stress())' |
    docker exec -i "$id" python -c '
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.request import Request, urlopen

body = sys.stdin.buffer.read()
assert len(body) == 65536


def run(_):
    start = perf_counter()
    request = Request("http://127.0.0.1:8080/api/compare", data=body,
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        result = json.load(response)
        assert len(result["plans"]) == 96
        return (perf_counter() - start) * 1000, result["best_id"]


with ThreadPoolExecutor(max_workers=2) as pool:
    warmup = list(pool.map(run, range(2)))
    measured = list(pool.map(run, range(20)))
assert len({best for _, best in warmup + measured}) == 1
elapsed = sorted(ms for ms, _ in measured)
print("Two clients, 20 requests, median/p95/max ms",
      [round(n, 2) for n in (median(elapsed), elapsed[18], max(elapsed))])
peak = Path("/sys/fs/cgroup/memory.peak")
if peak.is_file():
    print("Peak container memory in MiB", round(int(peak.read_text()) / 2**20, 2))
'
fi

# Optional supply-chain load check. One warmup pair, then six measured pairs.
if [ "${NETWORK_STRESS:-0}" = 1 ]; then
    docker exec -i "$id" python - <<'PY'
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import Barrier
from time import perf_counter
from urllib.request import Request, urlopen

base = "http://127.0.0.1:8080/api/ops/"
with urlopen(base + "networks/retail?count=500", timeout=15) as response:
    network = json.load(response)
body = json.dumps(network, separators=(",", ":")).encode()
stores = {(r["outlet"], r["sku"]): int(r["daily_cases"]) for r in network["outlets"]}
assert len({key[0] for key in stores}) == 500 and len(stores) == 1000
assert network["scale_pct"] == 100 and network["days"] == 21
demand = sum(stores.values()) * network["days"] + sum(
    int(r["cases"]) - stores[r["outlet"], r["sku"]] for r in network["demand"]
)


def run(gate):
    request = Request(base + "network", data=body, headers={"Content-Type": "application/json"})
    gate.wait(timeout=15)
    start = perf_counter()
    with urlopen(request, timeout=15) as response:
        assert response.status == 200
        result = json.load(response)
    ms = (perf_counter() - start) * 1000
    assert ms < 15000, f"Network response took {ms:.0f} ms"
    best = next(row for row in result["plans"] if row["id"] == result["best_id"])
    assert result["selected"] == best["id"] and result["feasible"] and best["eligible"]
    assert {(r["outlet"], r["sku"]) for r in result["stores"]} == stores.keys()
    assert len(result["timeline"]) == network["days"]
    assert all(p["demand"] == demand == p["filled"] + p["lost"] for p in result["plans"])
    assert sum(r["filled"] for r in result["timeline"]) == best["filled"]
    assert sum(r["lost"] for r in result["stockouts"]) == best["lost"]
    return ms, (best["id"], best["filled"], demand, best["adjusted_total_cents"])


with ThreadPoolExecutor(max_workers=2) as pool:
    pairs = []
    for _ in range(7):
        gate = Barrier(2)
        pairs.append(list(pool.map(run, (gate, gate))))
outcomes = {outcome for pair in pairs for _, outcome in pair}
assert len(outcomes) == 1, "Inconsistent regional supermarket plans"
elapsed = sorted(ms for pair in pairs[1:] for ms, _ in pair)
print("500 stores, 6 pairs, 12 timed responses. Median/max ms",
      [round(n, 2) for n in (median(elapsed), max(elapsed))])
print("Policy, cases filled, demand, adjusted cents", outcomes.pop())
for path in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
    peak = Path(path)
    if peak.is_file():
        print("Peak container memory in MiB", round(int(peak.read_text()) / 2**20, 2))
        break
else:
    print("Cgroup memory high-water mark unavailable.")
PY
fi
