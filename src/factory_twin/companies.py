"""Descriptive cost comparisons from a small, bundled annual-report panel."""

import csv
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from jinja2 import Environment

PANEL = Path(__file__).with_name("fixtures") / "companies.csv"
Basis = Literal["focus", "paired"]
NOTES = {
    "mixue": (
        (
            "Mixue includes FULU stores from December 2025. Group revenue covers sales to "
            "franchisees and other revenue. It differs from consumer spending at the stores."
        ),
        "Compare cases per truck and kilometers per delivery on existing routes before adding new stores.",
    ),
    "guming": (
        (
            "Group cost of sales covers more than transport. A change in the mix of goods and "
            "equipment sold to franchisees can move this ratio even at unchanged freight rates."
        ),
        "Separate opening equipment orders from recurring ingredient shipments when sizing trucks.",
    ),
    "mcdonalds": (
        (
            "Only 2,039 of 45,356 restaurants were company-operated at the end of 2025. "
            "That count fell by six while the system grew. Franchisee sales and food costs are excluded."
        ),
        "Match purchases to meals sold at the same company-operated restaurants before changing order sizes.",
    ),
    "yum-china": (
        (
            "Company-operated restaurants accounted for 15,060 of 18,101 locations in 2025. "
            "The procurement network also serves franchisees. Food and paper excludes delivery rider costs."
        ),
        "Track ingredient prices and delivery labor separately when testing larger replenishment batches.",
    ),
    "walmart": (
        (
            "Cost of sales includes goods and freight. Walmart records most US and international "
            "distribution center occupancy costs in selling, general and administrative expenses."
        ),
        "Combine facility costs with freight and inventory costs before consolidating routes.",
    ),
    "target": (
        (
            "Fulfillment includes facility staff, depreciation, outbound shipping and ship-from-store labor. "
            "Inbound and interfacility freight sit in merchandising. FY2023 had 53 weeks, then 52 each year."
        ),
        "Compare labor and outbound freight per order across store and warehouse fulfillment.",
    ),
}


def _growth(current, previous):
    return (Decimal(current) / Decimal(previous) - 1) * 100


def comparisons(basis: Basis = "focus") -> dict[str, list[dict]]:
    """Retain the reported series and identify the selected numerator separately."""
    firms = {}
    with PANEL.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            series = firms.setdefault(row["id"], [])
            use_total = basis == "paired" and row["cost_of_sales_m"]
            cost = Decimal(row["cost_of_sales_m"] if use_total else row["cost_m"])
            sales = Decimal(row["sales_m"])
            share = cost / sales
            row.update(
                selected_scope="Cost of sales" if use_total else row["cost_scope"],
                selected_cost_m=cost,
                cost_share_pct=share * 100,
                store_growth_pct=None,
                company_store_growth_pct=None,
                sales_growth_pct=None,
                cost_growth_pct=None,
                change_bp=None,
                static_share_cost_m=None,
                residual_m=None,
            )
            if series:
                previous = series[-1]
                prior_share = previous["cost_share_pct"] / 100
                benchmark = prior_share * sales
                row.update(
                    store_growth_pct=_growth(row["stores"], previous["stores"]),
                    sales_growth_pct=_growth(sales, previous["sales_m"]),
                    cost_growth_pct=_growth(cost, previous["selected_cost_m"]),
                    change_bp=(share - prior_share) * 10000,
                    static_share_cost_m=benchmark,
                    residual_m=cost - benchmark,
                )
                if row["company_stores"]:
                    row["company_store_growth_pct"] = _growth(
                        row["company_stores"], previous["company_stores"]
                    )
            series.append(row)
    return firms


def _download(content, filename):
    return Response(
        content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def register_companies(app: FastAPI, templates: Environment):
    @app.get("/companies", response_class=HTMLResponse)
    def companies(company: str = "mixue", basis: Basis = "focus"):
        firms = comparisons(basis)
        if company not in firms:
            raise HTTPException(404, "Unknown company.")
        years = firms[company]
        latest = [rows[-1] for rows in firms.values()]
        sources = {}
        for record in years:
            sources[record["source_url"]] = (f"FY{record['fiscal_year']}", record["source_pages"])
            if record["other_source_url"]:
                sources[record["other_source_url"]] = ("Prior", record["other_source_pages"])
        return templates.get_template("companies.html").render(
            basis=basis,
            firms=latest,
            years=years,
            firm=years[-1],
            sources=sources,
            notes=NOTES[company],
            max_change=max(abs(row["change_bp"]) for row in latest) or 1,
            number=lambda value: f"{Decimal(value):,f}",
        )

    @app.get("/companies.csv")
    def raw_data():
        return _download(PANEL.read_bytes(), "companies.csv")

    @app.get("/companies/analysis.csv")
    def calculated_data(basis: Basis = "focus"):
        rows = [r for series in comparisons(basis).values() for r in series]
        output = StringIO()
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: round(v, 6) if isinstance(v, Decimal) else v for k, v in row.items()}
            )
        return _download(output.getvalue(), f"companies-{basis}.csv")
