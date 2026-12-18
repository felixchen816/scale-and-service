"""Audit observed deliveries at shipment grain. No forecasting or cost imputation."""

import re
from collections import defaultdict
from datetime import date

MAX_ROWS = 25_000
UNKNOWN = "(Unknown)"
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DATE_RANGE = "1900-01-01 to 2099-12-31"
MISSING = {"", "n/a", "na", "null", "none", "-", "date not captured"}
USD = re.compile(r"\$?(?:[0-9]{1,10}|[0-9]{1,3}(?:,[0-9]{3}){1,2})(?:\.[0-9]{1,2})?")
LABEL = re.compile(r"[\w(][\w .,'’()#&+:/–—\-]{0,95}")


def _text(value):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 160:
        raise ValueError("Use short text fields of at most 160 characters.")
    return value.strip()


def _date(value, *, iso_only=False):
    """Parse calendar dates without depending on system locale or clock."""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        parsed = date.fromisoformat(value)
    elif not iso_only and re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", value):
        month, day, year = map(int, value.split("/"))
        parsed = date(year, month, day)
    elif not iso_only and re.fullmatch(r"[0-9]{1,2}-[A-Za-z]{3}-(?:[0-9]{2}|[0-9]{4})", value):
        day, name, year = value.split("-")
        parsed = date(
            int(year) + (2000 if len(year) == 2 else 0), MONTHS.index(name.lower()) + 1, int(day)
        )
    else:
        raise ValueError("Invalid calendar date.")
    if not 1900 <= parsed.year <= 2099:
        raise ValueError("Date outside accepted range.")
    return parsed


def _label(lines, key, warnings, exclusions):
    unique = set()
    for line in lines:
        text = line[key]
        if text.casefold() in MISSING:
            warnings.append(f"Missing {key}.")
            unique.add(UNKNOWN)
        elif not LABEL.fullmatch(text) or "://" in text:
            exclusions.append(f"Invalid {key}.")
            unique.add(UNKNOWN)
        else:
            unique.add(text)
    if len(unique) > 1:
        exclusions.append(f"Conflicting {key} values.")
        return "(Conflict)"
    return unique.pop()


def _observation(lines, key, cutoff, exclusions):
    dates = set()
    for line in lines:
        text = line[key]
        if text.casefold() in MISSING:
            dates.add(None)
            continue
        try:
            observed = _date(text)
        except ValueError:
            exclusions.append(f"Invalid {key} date.")
            return None
        # Hide later events before comparing lines to avoid exposing future outcomes.
        dates.add(None if key == "delivered" and observed > cutoff else observed)
    if len(dates) > 1:
        exclusions.append(f"Conflicting {key} dates.")
        return None
    return dates.pop()


def _price(lines, shipment_id):
    """All numeric entries are shipment totals in USD. Never add item rows."""
    amounts = set()
    for line in lines:
        raw = line["freight"]
        if raw.casefold() in MISSING:
            continue
        if USD.fullmatch(raw):
            whole, _, fraction = raw.lstrip("$").replace(",", "").partition(".")
            amounts.add(int(whole) * 100 + int(fraction.ljust(2, "0")))
        elif re.fullmatch(r"See " + re.escape(shipment_id) + r" \(ID#:[0-9]+\)", raw):
            continue  # SCMS cross-reference to the first line of this same shipment.
        else:
            return None, "No unambiguous numeric shipment freight."
    if len(amounts) > 1:
        return None, "Conflicting shipment freight."
    if not amounts:
        return None, "Missing shipment freight."
    return amounts.pop(), ""


def _shipment(shipment_id, lines, cutoff):
    warnings, exclusions = [], []
    lane = _label(lines, "lane", warnings, exclusions)
    service = _label(lines, "service", warnings, exclusions)
    promise = _observation(lines, "promise", cutoff, exclusions)
    delivered = _observation(lines, "delivered", cutoff, exclusions)
    if promise is None and not exclusions:
        exclusions.append("Missing scheduled date.")

    late_days = freight = None
    if exclusions:
        status = "Excluded"
    elif promise > cutoff or delivered is None:
        status = "Pending"
        warnings.append(
            "Scheduled after cutoff." if promise > cutoff else "No delivery observed by cutoff."
        )
    else:
        late_days = max((delivered - promise).days, 0)
        status = "Late" if late_days else "On time"
        freight, issue = _price(lines, shipment_id)
        if issue:
            warnings.append(issue)
    return {
        "id": shipment_id,
        "lane": lane,
        "service": service,
        "promise": promise.isoformat() if promise else "",
        "delivered": delivered.isoformat() if delivered else "",
        "status": status,
        "overdue": status == "Pending" and promise <= cutoff,
        "late_days": late_days,
        "freight_cents": freight,
        "lines": len(lines),
        "reason": " ".join(dict.fromkeys(exclusions + warnings)),
    }


def _summary(items):
    late = sum(item["status"] == "Late" for item in items)
    on_time = sum(item["status"] == "On time" for item in items)
    eligible = late + on_time
    charges = [item["freight_cents"] for item in items if item["freight_cents"] is not None]
    return {
        "shipments": len(items),
        "eligible": eligible,
        "late": late,
        "on_time": on_time,
        "pending": sum(item["status"] == "Pending" for item in items),
        "overdue": sum(item["overdue"] for item in items),
        "excluded": sum(item["status"] == "Excluded" for item in items),
        "late_pct": 100 * late / eligible if eligible else None,
        "coverage_pct": 100 * eligible / len(items) if items else None,
        "freight_cents": sum(charges) if charges else None,
        "priced": len(charges),
    }


def analyze(rows: list[dict], as_of: str) -> dict:
    """One result per shipment ID. Row references count the CSV header as row one."""
    try:
        cutoff = _date(as_of, iso_only=True)
    except (ValueError, TypeError):
        raise ValueError(f"Choose an as_of date in YYYY-MM-DD format, {DATE_RANGE}.") from None
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError(f"Send a list of up to {MAX_ROWS:,} delivery rows.")

    by_id = defaultdict(list)
    first_line, exceptions = {}, []
    for row_number, raw in enumerate(rows, start=2):
        if not isinstance(raw, dict):
            # Row shape is user data. The HTTP adapter reports all schema issues as ValueError.
            raise ValueError(f"Row {row_number} must be a mapped delivery row.")  # noqa: TRY004
        try:
            line = {
                key: _text(raw.get(key))
                for key in ("id", "lane", "service", "promise", "delivered", "freight")
            }
        except ValueError as exc:
            raise ValueError(f"Row {row_number}. {exc}") from None
        key = line["id"]
        if key.casefold() in MISSING or not LABEL.fullmatch(key) or "://" in key:
            exceptions.append(
                {"row": row_number, "id": "", "reason": "Missing or invalid shipment ID."}
            )
            continue
        by_id[key].append(line)
        first_line.setdefault(key, row_number)

    unidentified = len(exceptions)
    shipments, groups, months = [], defaultdict(list), defaultdict(list)
    for key, lines in by_id.items():
        item = _shipment(key, lines, cutoff)
        shipments.append(item)
        groups[item["lane"], item["service"]].append(item)
        if item["promise"] and item["promise"] <= as_of:
            months[item["promise"][:7]].append(item)
        if item["status"] == "Excluded" or (item["status"] != "Pending" and item["reason"]):
            exceptions.append({"row": first_line[key], "id": key, "reason": item["reason"]})

    return {
        "as_of": as_of,
        "input_rows": len(rows),
        "unidentified": unidentified,
        "duplicate_lines": len(rows) - unidentified - len(by_id),
        "unique_ids": len(by_id),
        "overall": _summary(shipments),
        "groups": [
            {"lane": lane, "service": service, **_summary(items)}
            for (lane, service), items in sorted(groups.items())
        ],
        "monthly": [{"month": month, **_summary(items)} for month, items in sorted(months.items())],
        "shipments": shipments,
        "exceptions": sorted(exceptions, key=lambda x: x["row"]),
    }
