"""Local CSV/Parquet intake and a signed, effective-dated usage ledger."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal as D
from decimal import InvalidOperation
from pathlib import Path
from typing import Any

import duckdb

Row = dict[str, Any]
COLUMNS = {
    "usage": "record_id record_type workspace_id cloud sku_name usage_unit usage_end_time usage_quantity resource job run workload tag owner",
    "list_prices": "cloud sku_name usage_unit currency_code price_start_time price_end_time rate",
    "contract_prices": "cloud sku_name usage_unit currency_code price_start_time price_end_time rate",
    "runs": "workspace_id job run success duration_s units retry_share coverage",
    "resources": "workspace_id resource kind active_hours",
    "nodes": "workspace_id resource p95_cpu p95_memory coverage",
    "warehouse_events": "workspace_id resource idle_share coverage",
    "queries": "workspace_id resource query_busy_share coverage",
    "totals": "currency_code invoice cloud_infrastructure",
}
OPTIONAL = {"price_end_time", "resource", "job", "run", "workload", "tag", "owner"}
NUMBERS = set(
    [
        "rate",
        "duration_s",
        "units",
        "retry_share",
        "coverage",
        "active_hours",
        "p95_cpu",
        "p95_memory",
        "idle_share",
        "query_busy_share",
        "invoice",
        "cloud_infrastructure",
    ]
)


def number(text: str) -> D:
    try:
        n = D(text)
    except InvalidOperation as e:
        raise ValueError("Invalid decimal") from e
    if not n.is_finite() or n.adjusted() > 15 or n.as_tuple().exponent not in range(-12, 16):
        raise ValueError("Invalid decimal range")
    return n


def clean(name: str, r: Row) -> Row:
    for k, v in r.items():
        if not v:
            if k not in OPTIONAL or (name != "usage" and k != "price_end_time"):
                raise ValueError(f"Missing {name}.{k}")
            continue
        if k in NUMBERS:
            r[k] = number(v)
            if r[k] < 0 or (
                k
                in {
                    "retry_share",
                    "idle_share",
                    "query_busy_share",
                    "coverage",
                    "p95_cpu",
                    "p95_memory",
                }
                and r[k] > 1
            ):
                raise ValueError(f"Out of range {k}")
        if k.endswith("_time"):
            ts = datetime.fromisoformat(v)
            if not ts.tzinfo:
                raise ValueError("Timestamps require explicit offsets")
            r[k] = ts.astimezone(UTC)
    if name == "usage":
        q = number(r["usage_quantity"])
        flag = r["record_type"]
        if flag not in ("ORIGINAL", "RETRACTION", "RESTATEMENT") or (q < 0) != (
            flag == "RETRACTION"
        ):
            raise ValueError("Invalid correction or signed quantity")
        r["usage_quantity"] = q
        if r["run"] and not r["job"]:
            raise ValueError("Run requires job")
    if name == "runs" and r["success"] not in {"0", "1"}:
        raise ValueError("success must be 0 or 1")
    if "currency_code" in r:
        code = r["currency_code"]
        if len(code) != 3 or not code.isascii() or not code.isalpha() or not code.isupper():
            raise ValueError("Expected uppercase currency code")
    if (
        name.endswith("prices")
        and r["price_end_time"]
        and r["price_end_time"] <= r["price_start_time"]
    ):
        raise ValueError("Invalid rate window")
    return r


def load(folder: Path) -> dict[str, list[Row]]:
    folder = folder.resolve(strict=True)
    if any(c in str(folder) for c in "*?[]"):
        raise ValueError("No globs in input paths")
    tables: dict[str, list[Row]] = {}
    with duckdb.connect(config={"threads": 2, "autoinstall_known_extensions": False}) as db:
        db.execute("SET TimeZone='UTC'")
        for name, cols in COLUMNS.items():
            paths = [p for ext in (".csv", ".parquet") if (p := folder / (name + ext)).exists()]
            if not paths and name not in {"usage", "list_prices"}:
                continue
            if len(paths) != 1 or paths[0].is_symlink() or not paths[0].is_file():
                raise ValueError(f"Expected one local {name} export")
            path = paths[0]
            read = (
                "read_csv(?,header=true,all_varchar=true,delim=',')"
                if path.suffix == ".csv"
                else "read_parquet(?)"
            )
            projection = ", ".join(f'CAST("{k}" AS VARCHAR)' for k in cols.split())
            query = db.execute(f"SELECT {projection} FROM {read}", [str(path)])
            rows = []
            while chunk := query.fetchmany(5000):
                for row in chunk:
                    rows.append(
                        clean(
                            name,
                            dict(zip(cols.split(), [(v or "").strip() for v in row], strict=True)),
                        )
                    )
            tables[name] = rows
    return tables


def key(row: Row, fields: str) -> tuple[str, ...]:
    return tuple(row[k] for k in fields.split())


def indexed(rows: list[Row], fields: str) -> dict[tuple[str, ...], Row]:
    out = {}
    for r in rows:
        k = key(r, fields)
        if k in out:
            raise ValueError(f"Duplicate key for {fields}")
        out[k] = r
    return out


def price_usage(tables: dict[str, list[Row]]) -> tuple[list[Row], list[Row]]:
    """Fail closed on price ambiguity. An unmatched record never has zero cost."""
    issues = []
    priced = []
    usage = tables["usage"]
    indexed(usage, "record_id")
    cols = "cloud sku_name usage_unit"
    rates: dict[tuple[str, ...], list[Row]] = {}
    for basis in ("list", "contract"):
        for price in tables.get(basis + "_prices", []):
            rates.setdefault((basis, *key(price, cols)), []).append(price)
    for item in usage:
        ts = item["usage_end_time"]
        row = {**item, "period": ts.strftime("%Y-%m")}
        for basis in ("list", "contract"):
            if basis == "contract" and "contract_prices" not in tables:
                continue
            hits = [
                p
                for p in rates.get((basis, *key(row, cols)), [])
                if p["price_start_time"] <= ts
                and (not p["price_end_time"] or ts < p["price_end_time"])
            ]
            if len(hits) != 1:
                reason = (
                    "missing"
                    if not hits
                    else "duplicate"
                    if all(p == hits[0] for p in hits)
                    else "ambiguous"
                )
                issues.append(dict(record_id=row["record_id"], basis=basis, issue=reason))
                continue
            p = hits[0]
            row[basis + "_currency"] = p["currency_code"]
            row[basis + "_rate"] = p["rate"]
            row[basis + "_cost"] = p["rate"] * row["usage_quantity"]
        priced.append(row)
    return priced, issues
