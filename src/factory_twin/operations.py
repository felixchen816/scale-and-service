"""Normalize tabular exports to independent, clock-based planning runs."""

import hashlib
import itertools
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .inputs import _object

VERSION = 2
MAX_INPUT = 8 * 1024 * 1024
CURRENCIES = ("USD", "EUR", "GBP", "CNY", "CAD", "AUD", "MXN", "INR", "SGD")
# Required columns are indicated by *. Values may be entered as text to keep leading zeros.
FIELDS = {
    "orders": "id* sku quantity* lane* release promise* pack_min ready service step",
    "routes": "sku* step* station* setup_sec unit_sec*",
    "stations": "station* servers*",
    "stops": "station* start* end*",
    "quotes": "lane* service* cutoff* departure* transit_min* price*",
    "changes": "station* servers* cost*",
    "actuals": "id* ready delivered cost",
    "production": "batch_id* sku* station* start* end* quantity*",
    "deliveries": "id* lane service promise* delivered* freight",
    "depots": "dc* daily_cost* holding*",
    "supply": "dc* sku* capacity* on_hand* unit_cost* tier_cases tier_cost",
    "lanes": "lane* dc* truck_cases* lead_days* truck_cost* drop_cost*",
    "outlets": "outlet* lane* sku* on_hand* safety* holding* daily_cases*",
    "demand": "outlet* sku* date* cases*",
}
LIMITS = {
    "orders": 2000,
    "routes": 5000,
    "stations": 32,
    "stops": 2500,
    "quotes": 10000,
    "changes": 2,
    "actuals": 2000,
    "production": 25000,
    "deliveries": 25000,
    "depots": 100,
    "supply": 2000,
    "lanes": 500,
    "outlets": 5000,
    "demand": 25000,
}
PLAN_TABLES = tuple(list(FIELDS)[:7])
NETWORK_TABLES = ("depots", "supply", "lanes", "outlets", "demand")


class BadData(ValueError):
    """Report source positions and correction hints, never whole rows."""

    def __init__(self, issues):
        self.issues = issues if isinstance(issues, list) else [issues]
        super().__init__(self.issues[0])


def _reject_constant(_):
    raise ValueError("Nonfinite number")


def read_payload(raw):
    if len(raw) > MAX_INPUT:
        raise BadData("Mapped data exceeds 8 MiB. Split this file by period.")
    try:
        # Keep decimal text. Never round a price, timestamp or identifier in the parser.
        data = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_object,
            parse_float=str,
            parse_constant=_reject_constant,
        )
        if not isinstance(data, dict):
            raise BadData("Expected a mapped table or a version 2 planning file.")
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise BadData("Use a UTF-8 JSON object with unique, supported field names.") from exc
    return data


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def fields(table):
    return [k.rstrip("*") for k in FIELDS[table].split()]


def tabular(table, rows):
    if not isinstance(rows, list) or len(rows) > LIMITS[table]:
        raise BadData(f"{table} must be a list of up to {LIMITS[table]:,} records.")
    allowed = fields(table)
    required = {key[:-1] for key in FIELDS[table].split() if key.endswith("*")}
    clean = []
    for i, record in enumerate(rows, 2):
        prefix = f"{table} row {i}"
        if not isinstance(record, dict) or set(record).difference(allowed):
            raise BadData(f"{prefix} has unsupported columns. Check the mapping.")
        if not required.issubset(record):
            raise BadData(f"{prefix} needs {', '.join(sorted(required.difference(record)))}.")
        row = {}
        for key in allowed:
            value = record.get(key, "")
            if type(value) not in (str, int) or len(str(value)) > 150:
                raise BadData(f"{prefix} · {key} must be text or a number up to 150 characters.")
            row[key] = str(value).strip()
            if not row[key].isprintable() and row[key]:
                raise BadData(f"{prefix} · {key} includes unsupported control characters.")
        clean.append(row)
    return clean


def zone(name):
    if isinstance(name, str) and len(name) < 70:
        try:
            return ZoneInfo(name)
        except (ValueError, ZoneInfoNotFoundError):
            pass
    raise BadData("Use a valid IANA time zone such as America/Los_Angeles or Asia/Shanghai.")


def clock(text, tz):
    if not isinstance(text, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?", text
    ):
        raise ValueError("use YYYY-MM-DD HH:MM[:SS] with an optional UTC offset")
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("invalid date or time") from None
    if not 1970 <= t.year <= 2100:
        raise ValueError("year must be 1970–2100")
    if t.tzinfo is None:
        t = t.replace(tzinfo=tz)
        if t.utcoffset() != t.replace(fold=1).utcoffset():
            raise ValueError("ambiguous or skipped local time. Supply an explicit UTC offset")
    return int(t.astimezone(UTC).timestamp())


def amount(value, scale=1, maximum=1000000000, minimum=0):
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,3})?", str(value)):
        raise ValueError("use a nonnegative decimal without commas or currency symbols")
    number = Decimal(value) * scale
    if not minimum <= number <= maximum or number != int(number):
        raise ValueError(
            f"value must resolve to whole units in range {minimum}–{maximum} after multiplying by {scale}"
        )
    return int(number)


def normalize(payload):
    if type(payload.get("version")) is not int or payload["version"] != VERSION:
        raise BadData("Use version 2. Open older minute scenarios in the teaching lab.")
    if set(payload).difference(
        (*PLAN_TABLES, "version", "as_of", "horizon", "buffer_min", "currency", "timezone")
    ):
        raise BadData("Unexpected planning fields. Import a version 2 workspace or map a CSV.")
    if payload.get("currency") not in CURRENCIES:
        raise BadData("Choose one supported currency for all charges.")
    tz = zone(payload.get("timezone"))
    data = {}
    for key in ("as_of", "horizon"):
        try:
            data[key] = clock(payload.get(key), tz)
        except ValueError as exc:
            raise BadData(f"{key} · {exc}") from None
    if not 0 < data["horizon"] - data["as_of"] <= 93 * 86400:
        raise BadData("Production horizon must be later than the snapshot and within 93 days.")
    try:
        data["buffer"] = amount(payload.get("buffer_min", 0), 60, 86400)
    except ValueError as exc:
        raise BadData(f"Safety buffer · {exc}") from None

    def name(v):
        if not v or v.casefold() in {"__proto__", "prototype", "constructor"}:
            raise ValueError("enter a non-empty, non-reserved identifier")
        return v

    def time(v):
        return clock(v, tz)

    def convert(row_table, record):
        nonlocal field

        def take(key, convert_fn=name, fallback=None):
            nonlocal field
            field = key
            return convert_fn(record[key]) if record[key] or fallback is None else fallback

        def optional_time(key):
            return take(key, time) if record[key] else None

        def optional_cost(key):
            return take(key, cents) if record[key] else None

        def positive(v):
            return amount(v, maximum=10_000_000, minimum=1)

        def cents(v):
            return amount(v, 100, 10_000_000_000)

        def servers(v):
            return amount(v, maximum=128, minimum=1)

        def minutes(v):
            return amount(v, 60, 366 * 86400)

        if row_table == "orders":
            ready = optional_time("ready")
            release = optional_time("release")
            if ready is None and (not record["sku"] or release is None):
                raise ValueError("provide SKU and release for production or ready for packed stock")
            if release is not None and ready is not None and ready < release:
                raise ValueError("packed time precedes release")
            if ready is None and release >= data["horizon"]:
                raise ValueError("release falls outside the planning horizon")
            step, pack = take("step", positive, 1), take("pack_min", minutes, 0)
            if ready is not None and (step != 1 or pack):
                raise ValueError("ready is already packed. Clear step and pack_min")
            return {
                "id": take("id"),
                "sku": take("sku", name, ""),
                "quantity": take("quantity", positive),
                "lane": take("lane"),
                "explicit_release": release,
                "release": release if release is not None else ready,
                "promise": take("promise", time),
                "pack": pack,
                "ready": ready,
                "service": take("service", name, ""),
                "step": step,
            }
        if row_table == "routes":
            return {
                "sku": take("sku"),
                "step": take("step", positive),
                "station": take("station"),
                "setup": take("setup_sec", amount, 0),
                "unit": take("unit_sec", lambda v: Decimal(amount(v, 1000)) / 1000),
            }
        if row_table == "stations":
            return {"station": take("station"), "servers": take("servers", servers)}
        if row_table == "stops":
            return {
                "station": take("station"),
                "start": take("start", time),
                "end": take("end", time),
            }
        if row_table == "quotes":
            return {
                "lane": take("lane"),
                "service": take("service"),
                "cutoff": take("cutoff", time),
                "departure": take("departure", time),
                "transit": take("transit_min", minutes),
                "cents": take("price", cents),
            }
        if row_table == "changes":
            return {
                "station": take("station"),
                "servers": take("servers", servers),
                "cents": take("cost", cents),
            }
        return {
            "id": take("id"),
            "ready": optional_time("ready"),
            "delivered": optional_time("delivered"),
            "cents": optional_cost("cost"),
        }

    issues = []
    field = ""
    for table in PLAN_TABLES:
        data[table] = []
        for i, row in enumerate(tabular(table, payload.get(table, [])), 2):
            field = ""
            try:
                data[table].append(convert(table, row))
            except ValueError as exc:
                issues.append(f"{table} row {i} · {field} · {exc}")
                if len(issues) >= 20:
                    raise BadData(issues) from None
    if issues:
        raise BadData(issues)
    _validate(data)
    return data


def _validate(d):
    if not d["orders"]:
        raise BadData("Orders · import at least one order.")
    for key, columns in [
        ("orders", ["id"]),
        ("routes", ["sku", "step"]),
        ("stations", ["station"]),
        ("quotes", ["lane", "service", "departure"]),
        ("changes", ["station", "servers"]),
        ("actuals", ["id"]),
    ]:
        seen = {}
        for i, row in enumerate(d[key], 2):
            token = tuple(row[k] for k in columns)
            if token in seen:
                raise BadData(
                    f"{key} row {i} · duplicate {', '.join(columns)} from row {seen[token]}."
                )
            seen[token] = i
    stations = {r["station"]: r["servers"] for r in d["stations"]}
    for key in ("routes", "stops", "changes"):
        for i, r in enumerate(d[key], 2):
            if r["station"] not in stations:
                raise BadData(f"{key} row {i} · unknown station. Match the stations table.")
    windows = defaultdict(list)
    for i, stop in enumerate(d["stops"], 2):
        if stop["start"] >= stop["end"]:
            raise BadData(f"stops row {i} · end must follow start.")
        windows[stop["station"]].append((stop["start"], stop["end"], i))
    for group in windows.values():
        group.sort()
        for prev, curr in itertools.pairwise(group):
            if prev[1] > curr[0]:
                raise BadData(f"stops row {curr[2]} · overlapping time window with row {prev[2]}.")
    for i, row in enumerate(d["changes"], 2):
        if row["servers"] <= stations[row["station"]]:
            raise BadData(f"changes row {i} · enter the higher total server count.")
    routes = defaultdict(list)
    for i, row in enumerate(d["routes"], 2):
        if not row["setup"] + row["unit"]:
            raise BadData(f"routes row {i} · service must take positive time.")
        routes[row["sku"]].append(row["step"])
    d["routes"].sort(key=lambda row: (row["sku"], row["step"]))
    for sku, steps in routes.items():
        if sorted(steps) != list(range(1, len(steps) + 1)) or len(steps) > 50:
            raise BadData(f"routes · check step numbers for {sku}. Use 1 through 50 with no gaps.")
    offers = defaultdict(set)
    for i, q in enumerate(d["quotes"], 2):
        if q["cutoff"] > q["departure"]:
            raise BadData(f"quotes row {i} · cutoff must be at or before departure.")
        offers[q["lane"]].add(q["service"])
        if len(offers[q["lane"]]) > 24:
            raise BadData(f"quotes row {i} · limit 24 services per lane.")
    ids = {o["id"] for o in d["orders"]}
    visits = options = 0
    for i, o in enumerate(d["orders"], 2):
        if o["ready"] is None:
            n = len(routes[o["sku"]])
            if o["step"] > n:
                raise BadData(
                    f"orders row {i} · no matching SKU and step in routes. Check spelling and case."
                )
            visits += n + 1 - o["step"]
        options += len(offers[o["lane"]])
    if visits * (1 + len(d["changes"])) * 2 > 30000 or options > 20000:
        raise BadData(
            "Reduce to 30,000 simulated operation visits and 20,000 order/service matches."
        )
    releases = {o["id"]: o["explicit_release"] for o in d["orders"]}
    for i, r in enumerate(d["actuals"], 2):
        if r["id"] not in ids:
            raise BadData(f"actuals row {i} · order ID missing from orders.")
        start = releases[r["id"]]
        if start is not None and any(
            t is not None and t < start for t in (r["delivered"], r["ready"])
        ):
            raise BadData(f"actuals row {i} · observed time precedes the order release.")
        if r["delivered"] is not None and r["ready"] is not None and r["delivered"] < r["ready"]:
            raise BadData(f"actuals row {i} · recorded delivery precedes packing.")


def reconcile(plan, orders, actuals):
    """Join observations only after decisions. No actual is an input to a forecast."""
    by_id = {row["id"]: row for row in actuals}
    promises = {o["id"]: o["promise"] for o in orders}
    rows = []
    for o in plan["orders"]:
        actual = by_id.get(o["id"])
        if not actual:
            continue

        def error(field, other, o=o, actual=actual):
            expected, observed = o[field], actual[other]
            return expected - observed if expected is not None and observed is not None else None

        rows.append(
            {
                "id": o["id"],
                "ready_error": error("ready", "ready"),
                "arrival_error": error("arrival", "delivered"),
                "freight_error": error("freight_cents", "cents"),
                "actual_delivery": actual["delivered"],
                "actual_ready": actual["ready"],
                "actual_cents": actual["cents"],
                "missed": (o["status"] == "On time" and actual["delivered"] > promises[o["id"]])
                if actual["delivered"] is not None
                else None,
            }
        )
    result = {"rows": rows}
    for key in ("ready_error", "arrival_error", "freight_error"):
        values = [r[key] for r in rows if r[key] is not None]
        result[key] = {
            "count": len(values),
            "mae": sum(map(abs, values)) / len(values) if values else None,
            "bias": sum(values) / len(values) if values else None,
            "median": median(values) if values else None,
        }
    return result
