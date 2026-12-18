"""Summarize observed production windows without changing a planning scenario."""

import re
from collections import defaultdict
from datetime import UTC, datetime
from statistics import fmean, median

MAX_ROWS = 25_000
FIELDS = ("batch_id", "sku", "station", "start", "end", "quantity")
_CLOCK = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:\.0{1,6})?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?"
)


def _clock(value):
    """Normalize aware readings to UTC, leaving unzoned wall times unzoned."""
    if not isinstance(value, str) or not _CLOCK.fullmatch(value.strip()):
        raise ValueError("use ISO date and time to whole seconds")
    try:
        time = datetime.fromisoformat(value.strip())
        return time.astimezone(UTC) if time.tzinfo else time
    except (ValueError, OverflowError) as exc:
        raise ValueError("invalid ISO date, time or offset") from exc


def _quantity(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,10}", value.strip()):
        value = int(value)
    if type(value) is not int or not 1 <= value <= 1_000_000_000:
        raise ValueError("expected a whole unit count from 1 to 1000000000")
    return value


def _label(value):
    value = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(value) <= 100 or not value.isprintable() or not value[0].isalnum():
        raise ValueError("use 1–100 printable characters starting with a letter or digit")
    if value.lower() in {"constructor", "prototype"}:
        raise ValueError("reserved identifier")
    return value


def _screen(rows, cutoff):
    """One accepted visit per batch, SKU and station. Never retain unknown fields."""
    by_key = defaultdict(list)
    exceptions = []

    def exclude(number, field, reason):
        exceptions.append({"row": number, "field": field, "reason": reason})

    parsers = {
        "batch_id": _label,
        "sku": _label,
        "station": _label,
        "start": _clock,
        "end": _clock,
        "quantity": _quantity,
    }
    for number, row in enumerate(rows, 2):
        if not isinstance(row, dict) or set(row) != parsers.keys():
            exclude(number, "columns", "expected " + ", ".join(FIELDS))
            continue
        item = {"row": number}
        try:
            for field, parse in parsers.items():
                item[field] = parse(row[field])
                if field in ("start", "end") and item[field].tzinfo != cutoff.tzinfo:
                    raise ValueError("match as_of by using offsets everywhere or nowhere")
        except ValueError as exc:
            exclude(number, field, str(exc))
            continue
        if item["end"] <= item["start"]:
            exclude(number, "end", "end must be after start")
            continue
        if item["end"] > cutoff:
            exclude(number, "end", "window ends after as_of")
            continue
        key = (item["batch_id"], item["sku"], item["station"])
        by_key[key].append(item)

    groups = defaultdict(list)
    for (_, sku, station), candidates in by_key.items():
        distinct = {(c["start"], c["end"], c["quantity"]) for c in candidates}
        if len(distinct) > 1:
            for item in candidates:
                exclude(item["row"], "batch_id", "conflicting records for batch, SKU and station")
            continue
        for duplicate in candidates[1:]:
            exclude(duplicate["row"], "batch_id", "duplicate batch, SKU and station")
        item = candidates[0]
        elapsed = int((item["end"] - item["start"]).total_seconds())
        item.update(
            start=item["start"].isoformat(),
            end=item["end"].isoformat(),
            lot_seconds=elapsed,
            seconds_per_unit=elapsed / item["quantity"],
        )
        groups[(station, sku)].append(item)
    return groups, sorted(exceptions, key=lambda e: e["row"])


def _p90(ordered):
    """Linear interpolation at zero-based index 0.9 × (n − 1)."""
    lower, tenths = divmod(9 * (len(ordered) - 1), 10)
    if not tenths:
        return ordered[lower]
    return ordered[lower] + (ordered[lower + 1] - ordered[lower]) * tenths / 10


def _summarize(station, sku, samples):
    # All times in a report are canonical ISO strings on the same clock.
    samples.sort(key=lambda s: (s["start"], s["end"], s["batch_id"]))
    count = len(samples)
    test_start = samples[-((count + 4) // 5)]["start"] if count >= 5 else None
    train, test, rates = [], [], []
    for item in samples:
        rates.append(item["seconds_per_unit"])
        if test_start and item["start"] >= test_start:
            item["split"] = "holdout"
            test.append(item)
        elif test_start and item["end"] > test_start:
            item["split"] = "crossing"
        else:
            item["split"] = "train"
            train.append(item["seconds_per_unit"])

    training_rate = median(train) if train else None
    errors = []
    if training_rate is not None:
        for item in test:
            predicted = training_rate * item["quantity"]
            error = predicted - item["lot_seconds"]
            item.update(predicted_lot_seconds=predicted, error_seconds=error)
            errors.append(error)

    rates.sort()
    return {
        "station": station,
        "sku": sku,
        "samples": count,
        "units": sum(s["quantity"] for s in samples),
        "batches": count,
        "start": samples[0]["start"],
        "end": max(s["end"] for s in samples),
        "p50_seconds": median(rates),
        "p90_seconds": _p90(rates),
        "median_lot_seconds": median(s["lot_seconds"] for s in samples),
        "train_samples": len(train),
        "holdout_samples": len(test),
        "crossing_samples": count - len(train) - len(test),
        "training_p50_seconds": training_rate,
        "mae_seconds": fmean(map(abs, errors)) if errors else None,
        "bias_seconds": fmean(errors) if errors else None,
    }


def analyze(rows: list[dict], as_of: str) -> dict:
    """Summarize up to 25,000 normalized production windows complete at as_of."""
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError(f"expected a list of up to {MAX_ROWS} production records")
    try:
        cutoff = _clock(as_of)
    except ValueError as exc:
        raise ValueError(f"as_of must include a valid ISO date and time. {exc}") from exc
    selected, exceptions = _screen(rows, cutoff)
    groups = [_summarize(*key, selected[key]) for key in sorted(selected)]
    observations = sorted(
        (item for records in selected.values() for item in records),
        key=lambda item: item["row"],
    )
    return {
        "overall": {
            "rows": len(rows),
            "accepted": len(observations),
            "excluded": len(exceptions),
            "batches": len({item["batch_id"] for item in observations}),
            "skus": len({group["sku"] for group in groups}),
            "stations": len({group["station"] for group in groups}),
            "start": min((g["start"] for g in groups), default=None),
            "end": max((g["end"] for g in groups), default=None),
            "as_of": cutoff.isoformat(),
        },
        "groups": groups,
        "observations": observations,
        "exceptions": exceptions,
        "assumptions": [
            "All windows use UTC after offset conversion."
            if cutoff.tzinfo
            else "All windows use the same local clock. Daylight-saving transitions are unresolved.",
            "Each completed window counts once. Elapsed time includes any stops within the window.",
            "Percentiles use all accepted windows. P90 interpolates between adjacent rates.",
            "From five samples, test the latest 20% by start time, rounding up and keeping ties.",
            "Predict each held-out lot from the earlier median seconds per unit × actual quantity.",
            "Errors are in lot seconds. Positive bias means the estimate was too long.",
            "Check volume, product mix, server count and included stops before reusing a rate.",
        ],
    }
