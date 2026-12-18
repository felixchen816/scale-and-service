"""Public annual figures and the two selectable comparisons."""

import csv
from decimal import Decimal
from io import StringIO

import pytest
from httpx import ASGITransport, AsyncClient

from factory_twin.companies import PANEL, comparisons
from factory_twin.web import app

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as session:
        yield session


@pytest.mark.parametrize(
    "company,latest,change_bp,residual",
    [
        ("mixue", "2025-12-31", -15.4337, -51.7954),
        ("guming", "2025-12-31", -243.5304, -314.4896),
        ("mcdonalds", "2025-12-31", 40.4211, 39.1681),
        ("yum-china", "2025-12-31", -50.1706, -55.3833),
        ("walmart", "2026-01-31", -7.6537, -540.6656),
        ("target", "2026-01-31", 3.8819, 40.6744),
    ],
)
async def test_company_page(client, company, latest, change_bp, residual):
    years = comparisons()[company]
    assert len(years) == 3
    assert years[0]["change_bp"] is None
    row = years[-1]
    assert row["period_end"] == latest
    assert float(row["change_bp"]) == pytest.approx(change_bp, abs=0.00005)
    assert float(row["residual_m"]) == pytest.approx(residual, abs=0.00005)
    response = await client.get("/companies", params={"company": company})
    assert response.status_code == 200
    assert f"{change_bp:+.1f} bp" in response.text
    assert f"{abs(residual):,.2f} million {'below' if residual < 0 else 'above'}" in response.text
    assert row["sales_scope"] in response.text
    assert row["cost_scope"] in response.text
    assert response.text.count('aria-current="page"') == 1
    for year in years:
        assert year["period_end"] in response.text
        assert year["source_url"].startswith(("https://www.sec.gov/", "https://www1.hkexnews.hk/"))
        assert year["source_url"] in response.text
        if year["other_source_url"]:
            assert year["other_source_url"] in response.text


async def test_downloads_and_peer_definitions(client):
    raw = await client.get("/companies.csv")
    assert raw.content == PANEL.read_bytes()
    assert "attachment" in raw.headers["content-disposition"]
    for basis in ("focus", "paired"):
        report = await client.get("/companies/analysis.csv", params={"basis": basis})
        assert report.headers["content-type"].startswith("text/csv")
        assert f"companies-{basis}.csv" in report.headers["content-disposition"]
        rows = list(csv.DictReader(StringIO(report.text)))
        assert len(rows) == 18
        for index, row in enumerate(rows):
            price = Decimal(row["selected_cost_m"])
            sales = Decimal(row["sales_m"])
            if index % 3 == 0:
                assert row["residual_m"] == row["sales_growth_pct"] == ""
                continue
            prev = rows[index - 1]
            assert prev["id"] == row["id"]
            assert int(prev["fiscal_year"]) + 1 == int(row["fiscal_year"])
            benchmark = Decimal(prev["selected_cost_m"]) * sales / Decimal(prev["sales_m"])
            assert Decimal(row["static_share_cost_m"]) == round(benchmark, 6)
            assert Decimal(row["residual_m"]) == round(price - benchmark, 6)
            if basis == "paired" and row["cost_of_sales_m"]:
                assert row["selected_scope"] == "Cost of sales"
                assert price == Decimal(row["cost_of_sales_m"])
            else:
                assert price == Decimal(row["cost_m"])
        assert (
            Decimal(rows[8]["company_store_growth_pct"]) < 0 < Decimal(rows[8]["store_growth_pct"])
        )
    paired = await client.get("/companies?basis=paired")
    assert "Cost of sales as a share of group revenue" in paired.text
    assert "442.81 million above" in paired.text
    assert "/companies/analysis.csv?basis=paired" in paired.text


async def test_company_navigation(client):
    assert 'href="/companies"' in (await client.get("/")).text
    assert (await client.get("/companies")).status_code == 200
    assert (await client.get("/companies?company=unknown")).status_code == 404
    assert (await client.get("/companies?basis=other")).status_code == 422
