"""Clock-based workbooks and historical audits, isolated from the teaching API."""

import csv
import io
import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

import anyio
from anyio import to_process
from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response

from . import delivery_history, production_history
from .dispatch import dispatch, options
from .networks import network_example
from .operations import (
    CURRENCIES,
    FIELDS,
    LIMITS,
    MAX_INPUT,
    NETWORK_TABLES,
    PLAN_TABLES,
    BadData,
    fingerprint,
    normalize,
    read_payload,
    reconcile,
    tabular,
    zone,
)

ROOT = Path(__file__).parent / "fixtures"
OPERATIONS_TIMEOUT = 15
HISTORY = {
    "deliveries": ("2015-12-31", delivery_history.analyze),
    "production": ("2023-02-11T00:00:00", production_history.analyze),
}
SCMS = (
    "asn/dn #",
    "country",
    "shipment mode",
    "scheduled delivery date",
    "delivered to client date",
    "freight cost (usd)",
)


def example_rows(table):
    with (ROOT / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if table == "production":
            return list(rows)
        return [
            dict(
                zip(
                    ("id", "lane", "service", "promise", "delivered", "freight"),
                    [r[k] for k in SCMS],
                    strict=True,
                )
            )
            for r in rows
        ]


def example_plan():
    data = read_payload((ROOT / "dispatch.json").read_bytes())
    # Only the effective seconds per unit come from real production observations.
    history = production_history.analyze(example_rows("production"), HISTORY["production"][0])
    data["routes"] = [
        {
            "sku": g["sku"],
            "station": g["station"],
            "step": 1,
            "setup_sec": 0,
            "unit_sec": f"{g['p50_seconds']:.3f}",
        }
        for g in history["groups"]
    ]
    return data


def plan_result(payload, selected="", detail="", compact=False):
    data = normalize(payload)
    actuals = data.pop("actuals")
    result = dispatch(data)
    plans = result["plans"]
    selected = selected or result["best_id"]
    plan = next((p for p in plans if p["id"] == selected), None)
    if plan is None:
        raise BadData("Unknown plan. Rerun after changing capacity options.")
    if detail:
        order = next((o for o in plan["orders"] if o["id"] == detail), None)
        if order is None:
            raise BadData("Unknown order.")
        return {"offers": options(data, detail, order["ready"])}
    result.update(
        selected=selected,
        fingerprint=fingerprint(payload),
        currency=payload["currency"],
        timezone=payload["timezone"],
        observed=reconcile(plans[0], data["orders"], actuals),
        units="UTC epoch seconds, elapsed seconds, currency in hundredths",
        scope="One lot and shipment per order. Independent quotes, no shared truck limits. Forecast only.",
    )
    result.update(
        stops=data["stops"], as_of=data["as_of"], horizon=data["horizon"], buffer=data["buffer"]
    )
    for summary in plans:
        for record, order in zip(summary["orders"], data["orders"], strict=True):
            record.update(promise=order["promise"], release=order["release"])
        summary["changed"] = sum(
            a["service"] != b["service"]
            for a, b in zip(plans[0]["orders"], summary["orders"], strict=True)
        )
    if compact:
        for summary in plans:
            if summary["id"] not in (selected, "requested"):
                del summary["orders"]
    return result


def _csv_bytes(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    # Free text never becomes an executable formula, even with leading whitespace.
    for row in rows:
        writer.writerow(
            [
                "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                for v in row
            ]
        )
    return out.getvalue().encode("utf-8-sig")


def manifest(payload, selected, kind):
    result = plan_result(payload, selected, compact=True)
    tz = zone(payload["timezone"])
    plan = next(p for p in result["plans"] if p["id"] == result["selected"])

    def iso(t):
        return datetime.fromtimestamp(t, tz).isoformat() if t is not None else ""

    common = ["model", "input_sha256", "policy", "capacity_cents_once_per_plan", "plan", "currency"]
    prefix = [
        result["model_version"],
        result["fingerprint"],
        plan["policy"],
        plan["capacity_cents"],
        plan["id"],
        payload["currency"],
    ]
    records = []
    for source, base, row in zip(
        payload["orders"], result["plans"][0]["orders"], plan["orders"], strict=True
    ):
        if kind == "schedule":
            for step in row["trace"]:
                records.append(
                    [
                        *prefix,
                        iso(step["start"]),
                        iso(step["finish"]),
                        step["station"],
                        step["server"],
                        row["id"],
                        source.get("sku", ""),
                        source["quantity"],
                        step["step"],
                        step["service_seconds"],
                        step["earned_seconds"],
                    ]
                )
        else:
            records.append(
                [
                    *prefix,
                    row["id"],
                    source.get("sku", ""),
                    source["quantity"],
                    source["lane"],
                    source.get("service", ""),
                    base["status"],
                    row["service"],
                    iso(row["ready"]),
                    iso(row["cutoff"]),
                    iso(row["departure"]),
                    iso(row["arrival"]),
                    source["promise"],
                    row["status"],
                    row["slack"],
                    row["late_seconds"],
                    row["freight_cents"],
                    row["action"],
                    row["reason"],
                ]
            )
    if kind == "schedule":
        headers = [
            "start",
            "finish",
            "station",
            "server",
            "order",
            "sku",
            "quantity",
            "step",
            "required_seconds",
            "worked_seconds",
        ]
        records.sort(
            key=lambda r: (r[8], not r[6], datetime.fromisoformat(r[6]).timestamp() if r[6] else 0)
        )
    else:
        headers = [
            "order",
            "sku",
            "quantity",
            "lane",
            "requested_service",
            "baseline",
            "service",
            "ready",
            "cutoff",
            "departure",
            "arrival",
            "promise_input",
            "projected_status",
            "slack_seconds",
            "late_seconds",
            "freight_cents",
            "action",
            "reason",
        ]
    return _csv_bytes([common + headers, *records])


def _job(task, raw, selected, compact, sheet):
    # All CPU and spreadsheet processing runs inside a cancellable worker process.
    try:
        if task in ("sheet", "read-plan", "workbook", "read-network", "network-workbook"):
            from .workbooks import read_plan, read_sheet, workbook

            if task == "sheet":
                result = read_sheet(raw, sheet)
            elif task == "read-network":
                result = read_plan(raw, network=True)
            elif task == "network-workbook":
                from .scale import evaluate

                data = read_payload(raw)
                evaluate(data)
                return workbook(data, network=True)
            elif task == "read-plan":
                result = read_plan(raw)
            else:
                data = read_payload(raw)
                normalize(data)
                return workbook(data)
        else:
            data = read_payload(raw)
            if task == "stock-card":
                from .scale import evaluate

                pair = (data.pop("outlet", None), data.pop("sku", None))
                if any(not isinstance(key, str) or not key for key in pair):
                    raise BadData("Select an outlet and SKU.")
                result = evaluate(data, selected=selected, focus=pair)
            elif task == "expansion":
                from .growth import expansion

                if set(data) != {"data", "added_pct", "daily_cost"} or not isinstance(
                    data["data"], dict
                ):
                    raise BadData("Supply data, added_pct and daily_cost.")
                result = expansion(**data)
                expanded = result["data"]
                for key in NETWORK_TABLES:
                    expanded[key] = tabular(key, expanded.get(key, []))
            elif task in ("network", "network-json"):
                from .scale import evaluate

                result = evaluate(data, selected=selected)
                result["fingerprint"] = fingerprint(data)
                if task == "network-json":
                    result = {**data, **{k: tabular(k, data.get(k, [])) for k in NETWORK_TABLES}}
            elif task == "read-json":
                normalize(data)
                # Preserve very long numeric IDs exactly in browser JSON.
                for table in PLAN_TABLES:
                    for row in data.get(table, []):
                        for key, value in row.items():
                            if isinstance(value, int) and abs(value) > 2**53 - 1:
                                row[key] = str(value)
                result = data
            elif task in HISTORY:
                if set(data).difference(("as_of", "rows")):
                    raise BadData("Send only as_of and the mapped rows.")
                rows = tabular(task, data["rows"]) if "rows" in data else example_rows(task)
                cutoff, analyze = HISTORY[task]
                result = analyze(rows, data.get("as_of", cutoff))
                result["fingerprint"] = fingerprint(
                    {"as_of": data.get("as_of", cutoff), "rows": rows}
                )
                result["source"] = "import" if "rows" in data else task
            elif task in ("manifest", "schedule"):
                return manifest(data, selected, task)
            elif task == "offers":
                order = data.pop("order", None)
                if not isinstance(order, str) or not order.strip():
                    raise BadData("Supply an order identifier.")
                result = plan_result(data, selected, order.strip())
            else:
                result = plan_result(data, selected, compact=compact)
        return json.dumps(
            result, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    except BadData as exc:
        return exc.issues
    except (ValueError, OverflowError) as exc:
        return [str(exc)[:280]]


async def run_calculation(function, *args):
    """Retry a lost process once within the existing deadline and concurrency slot."""
    # These workers only calculate a response. Replaying a request has no side effects.
    for attempt in range(2):
        try:
            return await to_process.run_sync(function, *args, cancellable=True)
        except anyio.BrokenWorkerProcess:
            if attempt:
                raise HTTPException(
                    503,
                    "Calculation worker unavailable. Retry with a smaller input.",
                    headers={"Retry-After": "1"},
                ) from None


def register_operations(app, templates, slots):
    @lru_cache(maxsize=1)
    def demo():
        payload = example_plan()
        result = plan_result(payload, compact=True)
        return templates.get_template("workspace.html").render(
            initial={
                "input": payload,
                "result": result,
                "fields": FIELDS,
                "limits": LIMITS,
                "tables": PLAN_TABLES,
                "networkTables": NETWORK_TABLES,
                "currencies": CURRENCIES,
                "dates": {k: v[0] for k, v in HISTORY.items()},
            },
            best=next(p for p in result["plans"] if p["id"] == result["best_id"]),
            count=len(payload["orders"]),
        )

    @app.get("/", response_class=HTMLResponse)
    def operations():
        return demo()

    @app.get("/api/ops/networks/{profile}")
    def sample_network(
        profile: Literal["tea", "kitchen", "retail", "sales"],
        count: int | None = Query(None, ge=1, le=1000),
    ):
        try:
            return network_example(profile, count)
        except BadData as exc:
            raise HTTPException(422, exc.issues) from None

    @app.get("/api/ops/schema")
    def ops_schema():
        return {
            "version": 2,
            "network_version": 1,
            "network_tables": NETWORK_TABLES,
            "network_example": "/api/ops/networks/tea",
            "fields": FIELDS,
            "limits": LIMITS,
            "example": example_plan(),
            "delivery_sample": example_rows("deliveries")[:2],
            "production_sample": example_rows("production")[:2],
        }

    @app.post("/api/ops/{task}")
    async def compute(
        request: Request,
        task: Literal[
            "dispatch",
            "production",
            "deliveries",
            "manifest",
            "schedule",
            "offers",
            "sheet",
            "read-plan",
            "workbook",
            "read-json",
            "network",
            "network-json",
            "stock-card",
            "expansion",
            "read-network",
            "network-workbook",
        ],
        selected: str = "",
        compact: bool = False,
        sheet: str = "",
    ):
        binary = task in ("sheet", "read-plan", "read-network")
        limit = 4194304 if binary else MAX_INPUT
        if (
            not binary
            and request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            raise HTTPException(415, "Use application/json.")
        if len(sheet) > 64 or len(selected) > 48:
            raise HTTPException(422, "Unsupported selection.")
        try:
            slots.acquire_nowait()
        except anyio.WouldBlock:
            raise HTTPException(
                429, "Planner busy. Please retry.", headers={"Retry-After": "1"}
            ) from None
        try:
            with anyio.fail_after(OPERATIONS_TIMEOUT):
                raw = bytearray()
                async for chunk in request.stream():
                    if len(chunk) + len(raw) > limit:
                        raise HTTPException(413, f"Input exceeds {limit // 1048576} MiB.")
                    raw.extend(chunk)
                output = await run_calculation(_job, task, bytes(raw), selected, compact, sheet)
                if isinstance(output, list):
                    raise HTTPException(422, output)
                if task in ("manifest", "schedule", "workbook", "network-workbook"):
                    excel = task in ("workbook", "network-workbook")
                    mime = (
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        if excel
                        else "text/csv"
                    )
                    name = task + (".xlsx" if excel else ".csv")
                    return Response(
                        output,
                        media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="{name}"'},
                    )
                return Response(output, media_type="application/json")
        except TimeoutError:
            raise HTTPException(
                504, "Processing timed out. Narrow the date range or reduce rows."
            ) from None
        finally:
            slots.release()
