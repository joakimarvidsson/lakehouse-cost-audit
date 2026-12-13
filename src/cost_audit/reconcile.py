"""Compare independently supplied totals to scoped monthly cost exports."""

import csv
import re
from decimal import Decimal as D
from pathlib import Path

from .ledger import Row, number

KEYS = ["provider", "period", "currency"]


def monthly(folder: Path, details: bool) -> dict[tuple[str, ...], D]:
    src = folder / ("services.csv" if details else "statement.csv")
    if src.is_symlink():
        raise ValueError("Linked ledger")
    keys = KEYS + (["service"] if details else [])
    seen = set()
    totals: dict[tuple[str, ...], D] = {}
    with src.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != keys + ["amount"]:
            raise ValueError("Unexpected ledger columns")
        for row in reader:
            if None in row or any(not v or v.strip() != v for v in row.values()):
                raise ValueError("Malformed row")
            if (
                row["provider"] not in {"aws", "bigquery", "snowflake"}
                or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", row["period"])
                or not re.fullmatch("[A-Z]{3}", row["currency"])
            ):
                raise ValueError("Invalid scope")
            identifier = tuple(row[k] for k in keys)
            if identifier in seen:
                raise ValueError("Duplicate ledger line")
            seen.add(identifier)
            k = identifier[:3]
            totals[k] = totals.get(k, D(0)) + number(row["amount"])
    if not seen:
        raise ValueError("Empty ledger")
    return totals


def reconcile(folder: Path) -> Row:
    costs = monthly(folder, True)
    statement = monthly(folder, False)
    rows = []
    for k in sorted(costs.keys() | statement.keys()):
        diff = costs[k] - statement[k] if k in costs and k in statement else None
        tolerance = {
            "USD": D(".01"),
            "AUD": D(".01"),
            "EUR": D(".01"),
            "GBP": D(".01"),
            "JPY": D(1),
        }.get(k[2], D(0))
        rows.append(
            dict(zip(KEYS, k, strict=True))
            | dict(
                detail=costs.get(k),
                statement=statement.get(k),
                delta=diff,
                tolerance=tolerance,
                matched=diff is not None and abs(diff) <= tolerance,
            )
        )
    return dict(reconciled=all(r["matched"] for r in rows), scopes=rows)
