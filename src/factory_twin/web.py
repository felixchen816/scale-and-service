"""Local, stateless HTTP adapter. Rendering and downloads use the same result."""

import csv
import io
from functools import lru_cache
from pathlib import Path
from typing import Literal

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import ValidationError

from . import APP_NAME
from .companies import register_companies
from .factory_page import factory_page
from .inputs import MAX_BYTES, Scenario, example, parse_scenario
from .operations_web import register_operations, run_calculation
from .planning import MODEL_VERSION, Result, Shipment, compare, minute, money

BASE = Path(__file__).parent
app = FastAPI(title=APP_NAME, version="3.0", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Environment(loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape())
templates.globals["app_name"] = APP_NAME
templates.filters.update(money=money, minute=minute)
slots = anyio.CapacityLimiter(2)
TIMEOUT = 5
register_operations(app, templates, slots)
register_companies(app, templates)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        }
    )
    return response


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_VERSION}


@app.get("/api/examples/{name}")
def fixture(name: Literal["teaching", "shift"]) -> Scenario:
    return example(name)


@app.get("/api/schema")
def schema():
    return {
        **Scenario.model_json_schema(),
        "examples": [example(name).model_dump() for name in ("teaching", "shift")],
    }


async def _read(request):
    if (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415, "Send application/json")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Scenario exceeds 64 KiB")
        raw.extend(chunk)
    try:
        return parse_scenario(bytes(raw))
    except ValidationError as exc:
        issues = exc.errors(include_url=False, include_context=False, include_input=False)
        messages = []
        for err in issues[:8]:
            name = ".".join(str(item)[:60] for item in err["loc"]) or "scenario"
            messages.append(f"{name} — {err['msg'].removeprefix('Value error, ')}")
        raise HTTPException(422, " • ".join(messages)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)[:180]) from None


def _compute(s, baseline_only):
    return compare(s, baseline_only=baseline_only)


async def _result(request, baseline_only=False):
    try:
        slots.acquire_nowait()
    except anyio.WouldBlock:
        raise HTTPException(
            429, "Planner busy. Please retry.", headers={"Retry-After": "1"}
        ) from None
    try:
        with anyio.fail_after(TIMEOUT):
            scenario = await _read(request)
            return await run_calculation(_compute, scenario, baseline_only)
    except TimeoutError:
        raise HTTPException(504, "Simulation timed out. Reduce the workload and retry.") from None
    finally:
        slots.release()


@app.post("/api/simulate")
async def simulate(request: Request) -> Result:
    """Unchanged line, all eligible freight choices."""
    return await _result(request, True)


@app.post("/api/compare")
async def comparison(request: Request) -> Result:
    return await _result(request)


def _render(name, result, plan="", order=0):
    options = {p.id: p for p in result.plans}
    key = plan or result.best_id or next(iter(result.nearest_ids), result.baseline_id)
    selected = options.get(key)
    if selected is None or order < 0 or order >= max(1, len(selected.shipments)):
        raise HTTPException(422, "Unknown plan or order")
    show = selected.shipments[order] if selected.shipments else None
    return templates.get_template(name + ".html").render(
        r=result,
        s=result.scenario,
        best=options.get(result.best_id),
        other=options.get(result.alternative_id),
        p=selected,
        run=result.runs[selected.run],
        sh=show,
        index=order,
        order=result.scenario.orders[order] if show else None,
        services={s.id: s for s in result.scenario.services},
        plans=options,
    )


@lru_cache(maxsize=1)
def _demo():
    # Cache only the fixed teaching fixture here, never a submitted scenario.
    return _render("index", compare(example("teaching")))


@app.get("/lab", response_class=HTMLResponse)
def home():
    return _demo()


@app.get("/factory", response_class=HTMLResponse)
def factory():
    return factory_page()


@app.post("/view", response_class=HTMLResponse)
async def view(request: Request, plan: str = "", order: int = 0):
    return _render("results", await _result(request), plan, order)


def _sheet(result, kind):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    common = [
        "model",
        "sha256",
        "plan",
        "production",
        "plan_service",
        "recommended",
        "tested_plans",
        "scope",
    ]
    order_columns = ["quantity", "release_min", "pack_min", *Shipment.model_fields]
    cost_columns = [
        "capacity_cents",
        "freight_cents",
        "total_cents",
        "on_time",
        "orders",
        "open_orders",
        "late_minutes",
        "completed_units",
        "final_wip",
        "feasible",
    ]
    writer.writerow(common + (order_columns if kind == "orders" else cost_columns))
    for p in result.plans:
        run = result.runs[p.run]
        base = [
            result.model_version,
            result.fingerprint,
            p.id,
            run.label,
            p.freight,
            result.best_id == p.id,
            len(result.plans),
            "Simulated USD cents and elapsed minutes. Projections only. Blanks unknown.",
        ]
        if kind == "orders":
            rows = [
                [order.quantity, order.release, order.pack, *sh.model_dump().values()]
                for order, sh in zip(result.scenario.orders, p.shipments, strict=True)
            ]
        else:
            rows = [
                [
                    p.capacity_cents,
                    p.freight_cents,
                    p.total_cents,
                    p.on_time,
                    p.order_count,
                    p.open_orders,
                    p.late_minutes,
                    run.completed,
                    run.total_wip,
                    p.feasible,
                ]
            ]
        for row in rows:
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in base + row
                ]
            )
    return buffer.getvalue()


@app.post("/export/{kind}")
async def export(request: Request, kind: Literal["costs", "orders", "memo", "results"]):
    result = await _result(request)
    if kind == "memo":
        return HTMLResponse(_render("memo", result))
    if kind == "results":
        return Response(result.model_dump_json(), media_type="application/json")
    return Response(
        _sheet(result, kind),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="factory-{kind}.csv"'},
    )
