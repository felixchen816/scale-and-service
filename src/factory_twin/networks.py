"""Reproducible, fictional multi-outlet networks. Prices are illustrative."""

import csv
from datetime import date, timedelta
from pathlib import Path

from .operations import NETWORK_TABLES, BadData

# One lane represents outlets close enough for a shared truck on one day.
PROFILES = {
    "tea": {
        "name": "Beverage shops",
        "days": 21,
        "count": 120,
        "depots": 2,
        "stops": 10,
        "truck": 300,
        "lead": 1,
        "fixed": 780,
        "drive": 135,
        "drop": 14,
        "holding": "0.12",
        "items": [("Tea base", 6, 475, "14.80", "13.90"), ("Cups", 4, 310, "10.20", "9.60")],
    },
    "kitchen": {
        "name": "Quick-service restaurants",
        "days": 21,
        "count": 240,
        "depots": 4,
        "stops": 8,
        "truck": 420,
        "lead": 1,
        "fixed": 1450,
        "drive": 198,
        "drop": 22,
        "holding": "0.38",
        "items": [
            ("Frozen cartons", 14, 990, "34.00", "31.50"),
            ("Dry goods", 7, 560, "19.50", "18.50"),
        ],
    },
    "retail": {
        "name": "Regional supermarkets",
        "days": 21,
        "count": 500,
        "depots": 5,
        "stops": 5,
        "truck": 960,
        "lead": 2,
        "fixed": 3750,
        "drive": 330,
        "drop": 45,
        "holding": "0.08",
        "items": [
            ("Pantry", 46, 5780, "24.00", "22.40"),
            ("Household", 24, 2990, "15.20", "14.50"),
        ],
    },
}


def network_example(profile, count=None):
    if count is not None and (
        profile == "sales" or type(count) is not int or not 1 <= count <= 1000
    ):
        raise BadData("Choose 1 to 1,000 outlets on a simulated network.")
    if profile == "sales":
        return sales_example()
    if profile not in PROFILES:
        raise BadData("Choose a network example.")
    p = PROFILES[profile]
    first = date(2027, 1, 4)
    data = {
        "version": 1,
        "currency": "USD",
        "start_date": first.isoformat(),
        "days": p["days"],
        "scale_pct": 100,
        "target_pct": 98,
        "cadence_days": 4,
        **{k: [] for k in NETWORK_TABLES},
    }
    for j in range(p["depots"]):
        dc = f"DC-{j + 1:02}"
        data["depots"].append({"dc": dc, "daily_cost": p["fixed"], "holding": "0.04"})
        for sku, _, capacity, price, tier in p["items"]:
            data["supply"].append(
                {
                    "dc": dc,
                    "sku": sku,
                    "capacity": capacity,
                    "on_hand": capacity // 2,
                    "unit_cost": price,
                    "tier_cases": capacity * 3 // 4,
                    "tier_cost": tier,
                }
            )
    for i in range(count or p["count"]):
        outlet = f"Store-{i + 1:04}"
        route = i // p["stops"]
        lane = f"Route-{route + 1:03}"
        if i % p["stops"] == 0:
            data["lanes"].append(
                {
                    "lane": lane,
                    "dc": data["depots"][route % p["depots"]]["dc"],
                    "truck_cases": p["truck"],
                    "lead_days": p["lead"],
                    "truck_cost": p["drive"],
                    "drop_cost": p["drop"],
                }
            )
        for j, (sku, rate, *_) in enumerate(p["items"]):
            units = max(1, (rate * (75 + ((i * 37 + j * 17) % 51)) + 50) // 100)
            data["outlets"].append(
                {
                    "outlet": outlet,
                    "lane": lane,
                    "sku": sku,
                    "on_hand": units * (p["lead"] + 1),
                    "safety": units,
                    "holding": p["holding"],
                    "daily_cases": units,
                }
            )
            # Explicit higher weekend consumption, with a second-week promotion.
            for day in (5, 6, 12, 13, 19, 20):
                data["demand"].append(
                    {
                        "outlet": outlet,
                        "sku": sku,
                        "date": (first + timedelta(days=day)).isoformat(),
                        "cases": units * (16 if day in (12, 13) else 12) // 10,
                    }
                )
    return data


def sales_example():
    """Adapt observed gross sales to a transparent unit-load replay."""
    with (Path(__file__).parent / "fixtures" / "retail.csv").open(
        newline="", encoding="utf-8-sig"
    ) as f:
        rows = list(csv.DictReader(f))
    dates = sorted({r["date"] for r in rows})
    with (Path(__file__).parent / "fixtures" / "opening_stock.csv").open(
        newline="", encoding="utf-8-sig"
    ) as f:
        stock = {(r["store"], r["sku"]): int(r["on_hand"]) for r in csv.DictReader(f)}
    stores = sorted({r["store"] for r in rows})
    skus = sorted({r["sku"] for r in rows})
    dc = "Central"
    zones = [f"Zone-{n + 1}" for n in range(4)]
    return {
        "version": 1,
        "currency": "USD",
        "start_date": dates[0],
        "days": len(dates),
        "scale_pct": 100,
        "target_pct": 98,
        "cadence_days": 4,
        "depots": [{"dc": dc, "daily_cost": 100, "holding": "0.05"}],
        "supply": [
            {
                "dc": dc,
                "sku": sku,
                "capacity": 38,
                "on_hand": 40,
                "unit_cost": "22.50",
                "tier_cases": 30,
                "tier_cost": "20.80",
            }
            for sku in skus
        ],
        "lanes": [
            {
                "lane": z,
                "dc": dc,
                "truck_cases": 80,
                "lead_days": 1,
                "truck_cost": 42,
                "drop_cost": 4,
            }
            for z in zones
        ],
        "outlets": [
            {
                "outlet": store,
                "lane": zones[i % 4],
                "sku": sku,
                "on_hand": stock[store, sku],
                "safety": 1,
                "holding": "0.08",
                "daily_cases": 0,
            }
            for i, store in enumerate(stores)
            for sku in skus
        ],
        "demand": [
            {"outlet": r["store"], "sku": r["sku"], "date": r["date"], "cases": int(r["demand"])}
            for r in rows
        ],
    }
