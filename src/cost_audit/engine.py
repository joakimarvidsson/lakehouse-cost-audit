"""Disjoint cost attribution, conservative hypotheses and cohort comparisons."""

from collections import defaultdict
from decimal import Decimal as D
from decimal import localcontext
from math import ceil
from pathlib import Path
from typing import Any

from .ledger import Row, indexed, key, load, price_usage

ZERO = D(0)
RULES = {
    "missing_tag": (
        "Assign a cost centre",
        "Misallocation",
        "Confirm owner and check next export",
        "Restore tag map",
    ),
    "retry": (
        "Eliminate repeated attempts",
        "Reduced resilience",
        "Replay failed inputs and compare success rate",
        "Reinstate retry policy",
    ),
    "idle_warehouse": (
        "Test a shorter auto-stop delay",
        "Cold starts",
        "Check queue depth and p95 latency",
        "Restore previous auto-stop",
    ),
    "oversized": (
        "Canary a smaller node size",
        "Memory pressure",
        "Compare spill, errors and p95",
        "Restore previous size",
    ),
    "interactive": (
        "Review interactive lifetime",
        "Interrupted sessions",
        "Confirm working hours with owner",
        "Restore schedule",
    ),
    "expensive_run": (
        "Inspect the outlier plan",
        "Changing data volume",
        "Compare input volume and query plan",
        "Revert plan changes",
    ),
}


def group(rows: list[Row], fields: str) -> dict[tuple[str, ...], list[Row]]:
    out: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for r in rows:
        out[key(r, fields)].append(r)
    return out


def amount(rows: list[Row], field: str = "list_cost") -> D:
    return sum((r[field] for r in rows), ZERO)


def summarize(rows: list[Row], fields: str, metric: str = "list_cost") -> list[Row]:
    return [
        {**dict(zip(fields.split(), k, strict=True)), metric: amount(v, metric)}
        for k, v in sorted(group(rows, fields).items())
    ]


def quotient(n: D, d: D) -> D | None:
    return n / d if d > 0 else None


def audit(folder: Path, synthetic: bool = False) -> Row:
    with localcontext() as ctx:
        ctx.prec = 72
        return calculate(load(folder), synthetic)


def metrics(costs: list[Row], runs: dict[tuple[str, ...], Row], currency: str) -> Row:
    run_fields = "workspace_id job run"
    ids = {key(a, run_fields) for a in costs if a["run"]}
    measured = [runs[i] for i in sorted(ids) if i in runs and runs[i]["coverage"] == 1]
    connected = bool(costs) and len(measured) == len(ids) and all(a["run"] for a in costs)
    stats: Row = dict(
        currency=currency,
        list_cost=amount(costs),
        modeled_low=ZERO,
        modeled_high=ZERO,
        measured_runs=len(measured),
        complete=connected,
        cost_per_success=None,
        cost_per_unit=None,
        p95_seconds=None,
        success_rate=None,
        units=None,
    )
    if connected:
        success = [m for m in measured if m["success"] == "1"]
        durations = sorted(m["duration_s"] for m in measured)
        units = amount(success, "units")
        stats.update(
            cost_per_success=quotient(amount(costs), D(len(success))),
            cost_per_unit=quotient(amount(costs), units),
            p95_seconds=durations[ceil(0.95 * len(durations)) - 1],
            success_rate=D(len(success)) / len(measured),
            units=units,
        )
    return stats


def calculate(tables: dict[str, list[Row]], synthetic: bool = False) -> Row:
    rows, issues = price_usage(tables)
    if issues:
        return dict(valid=False, synthetic=synthetic, pricing_issues=issues, record_count=len(rows))
    if len({r["period"] for r in rows}) > 1:
        raise ValueError("Scope each export to one UTC end month")
    runs = indexed(tables.get("runs", []), "workspace_id job run")
    telemetry = {
        n: indexed(tables.get(n, []), "workspace_id resource")
        for n in ("nodes", "resources", "warehouse_events", "queries")
    }
    indexed(tables.get("totals", []), "currency_code")
    summary: Row = dict(
        valid=True,
        synthetic=synthetic,
        record_count=len(rows),
        totals=[],
        findings=[],
        external_totals=tables.get("totals", []),
        telemetry=sorted(set(tables) - {"usage", "list_prices"}),
    )
    contract = "contract_prices" in tables
    summary["contract_totals"] = (
        summarize(rows, "contract_currency", "contract_cost") if contract else []
    )
    grain = "period workspace_id cloud sku_name usage_unit list_currency resource job run workload tag owner"
    allocations: list[Row] = []
    for k, parts in sorted(group(rows, grain).items()):
        q = amount(parts, "usage_quantity")
        if q < 0 or amount(parts) < 0 or (q == 0 and amount(parts) != 0):
            raise ValueError("Negative net quantity. Include the original records in scope.")
        if q == 0 and amount(parts) == 0:
            continue
        allocations.append(
            {**dict(zip(grain.split(), k, strict=True)), "quantity": q, "list_cost": amount(parts)}
        )
    summary["allocations"] = allocations
    summary["reconciliation"] = []
    by_sku = "period cloud sku_name usage_unit list_currency"
    allocated = group(allocations, by_sku)
    for k, parts in sorted(group(rows, by_sku).items()):
        delta = amount(parts) - amount(allocated[k])
        if delta or amount(parts, "usage_quantity") != amount(allocated[k], "quantity"):
            raise ValueError("Unreconciled ledger")
        summary["reconciliation"].append(
            {
                **dict(zip(by_sku.split(), k, strict=True)),
                "records": len(parts),
                "quantity": amount(parts, "usage_quantity"),
                "list_cost": amount(parts),
                "delta": delta,
                "rates": sorted(set(p["list_rate"] for p in parts)),
            }
        )
    summary["breakdowns"] = {
        f: summarize(allocations, "list_currency workspace_id " + f)
        for f in ("job", "workload", "tag", "resource")
    }
    run_fields = "workspace_id job run"
    by_run = group(allocations, run_fields)
    for rid, lines in by_run.items():
        if rid in runs and len({r["list_currency"] for r in lines}) > 1:
            raise ValueError("A run cannot be compared across currencies")
    summary["jobs"] = []
    for (currency,), lines in sorted(group(rows, "list_currency").items()):
        costs = [a for a in allocations if a["list_currency"] == currency]
        if amount(lines) != amount(costs):
            raise ValueError("Allocation mismatch")
        stats = metrics(costs, runs, currency)
        outliers = set()
        for (workspace, job_name), part in sorted(group(costs, "workspace_id job").items()):
            if not job_name:
                continue
            record = metrics(part, runs, currency)
            del record["modeled_low"], record["modeled_high"]
            record.update(workspace_id=workspace, job=job_name)
            summary["jobs"].append(record)
            # Median of other successful runs, without rescanning the entire ledger per entry.
            candidates = {key(a, run_fields) for a in part if a["run"]}
            peers = sorted(
                (amount(by_run[i]), i)
                for i in candidates
                if i in runs and runs[i]["coverage"] == 1 and runs[i]["success"] == "1"
            )
            positions = {rid: j for j, (_, rid) in enumerate(peers)}
            for rid in candidates:
                omitted = positions.get(rid, len(peers))
                count = len(peers) - int(rid in positions)
                if count >= 3:
                    lo = (count - 1) // 2
                    hi = count // 2
                    twice = peers[lo + int(lo >= omitted)][0] + peers[hi + int(hi >= omitted)][0]
                    if twice > 0 and amount(by_run[rid]) > twice:
                        outliers.add(rid)
        summary["totals"].append(stats)
        for idx, a in enumerate(allocations):
            if a["list_currency"] != currency or a["list_cost"] <= 0:
                continue
            wid = key(a, "workspace_id resource")
            run_id = key(a, run_fields)
            meta = telemetry["resources"].get(wid)
            nodes = telemetry["nodes"].get(wid)
            events = telemetry["warehouse_events"].get(wid)
            queries = telemetry["queries"].get(wid)
            job = runs.get(run_id)
            proposed: list[tuple[str, str, D, D]] = []
            if not a["tag"]:
                proposed.append(("missing_tag", "No cost-centre tag", ZERO, D(1)))
            if job and job["coverage"] == 1 and job["retry_share"] > 0:
                proposed.append(
                    (
                        "retry",
                        f"Retry cost share {job['retry_share']:.1%}",
                        job["retry_share"],
                        D(1),
                    )
                )
            if meta and meta["kind"] == "warehouse" and events and queries:
                coverage = min(events["coverage"], queries["coverage"])
                if (
                    coverage >= D(".9")
                    and events["idle_share"] >= D(".3")
                    and queries["query_busy_share"] <= D(".1")
                ):
                    proposed.append(
                        (
                            "idle_warehouse",
                            f"Idle {events['idle_share']:.1%}, busy {queries['query_busy_share']:.1%}",
                            events["idle_share"],
                            coverage,
                        )
                    )
            if meta and meta["kind"] == "interactive" and meta["active_hours"] > 48:
                proposed.append(("interactive", f"{meta['active_hours']} active hours", ZERO, D(1)))
            if (
                nodes
                and nodes["coverage"] >= D(".9")
                and max(nodes["p95_cpu"], nodes["p95_memory"]) < D(".3")
            ):
                proposed.append(
                    (
                        "oversized",
                        f"p95 CPU {nodes['p95_cpu']:.1%}, memory {nodes['p95_memory']:.1%}",
                        D(".25"),
                        nodes["coverage"],
                    )
                )
            if job and job["coverage"] == 1 and run_id in outliers:
                proposed.append(("expensive_run", "Run exceeds twice the peer median", ZERO, D(1)))
            best = max((p[2] for p in proposed), default=ZERO)
            for rule, evidence, share, coverage in proposed:
                action, risk, validation, rollback = RULES[rule]
                selected = share > 0 and share == best
                if selected:
                    best = ZERO
                base = a["list_cost"] * share if selected else ZERO
                low, high = base * D(".25"), base * D(".75")
                stats["modeled_low"] += low
                stats["modeled_high"] += high
                summary["findings"].append(
                    dict(
                        rule=rule,
                        owner=a["owner"] or "unknown",
                        resource=a["resource"] or "unassigned",
                        workspace=a["workspace_id"],
                        job=a["job"],
                        run=a["run"],
                        allocation=idx,
                        currency=currency,
                        evidence=evidence,
                        coverage=coverage,
                        confidence="medium" if rule == "retry" else "low",
                        counterfactual=action,
                        risk=risk,
                        validation=validation,
                        rollback=rollback,
                        low=low,
                        high=high,
                        disposition="modeled" if selected else "overlap" if share else "review",
                    )
                )
    return summary


def compare(before: Row, after: Row) -> list[Row]:
    if not before.get("valid") or not after.get("valid"):
        raise ValueError("Two valid audits required")

    def signature(data: Row, currency: str) -> set[tuple[Any, ...]]:
        return {
            (a["cloud"], a["sku_name"], a["usage_unit"], tuple(a["rates"]))
            for a in data["reconciliation"]
            if a["list_currency"] == currency
        }

    def scope(data: Row, currency: str) -> set[tuple[str, ...]]:
        return {
            key(a, "workspace_id job workload")
            for a in data["allocations"]
            if a["list_currency"] == currency
        }

    def jobs(data: Row, currency: str) -> dict[tuple[str, ...], Row]:
        return {key(j, "workspace_id job"): j for j in data["jobs"] if j["currency"] == currency}

    def degraded(x: Row, y: Row) -> bool:
        return bool(y["p95_seconds"] > x["p95_seconds"] or y["success_rate"] < x["success_rate"])

    a, b = [{r["currency"]: r for r in data["totals"]} for data in (before, after)]
    out = []
    for c in sorted(set(a) | set(b)):
        x, y = a.get(c), b.get(c)
        reasons = []
        if (
            not x
            or not y
            or not x["complete"]
            or not y["complete"]
            or not x["units"]
            or not y["units"]
        ):
            reasons.append("missing currency, workload volume or run telemetry")
        else:
            for view in (before, after):
                if any(
                    len(k["rates"]) != 1 for k in view["reconciliation"] if k["list_currency"] == c
                ):
                    reasons.append("within-period price transition")
                    break

            previous, current = jobs(before, c), jobs(after, c)
            old_scope, new_scope = scope(before, c), scope(after, c)
            common = previous.keys() & current.keys()
            if (
                x["units"] != y["units"]
                or previous.keys() != current.keys()
                or old_scope != new_scope
                or any(previous[j]["units"] != current[j]["units"] for j in common)
            ):
                reasons.append("workload changed")
            # The available service metrics cover whole jobs only.
            for group, job_rows in ((old_scope, previous), (new_scope, current)):
                if (
                    len(group) != len(job_rows)
                    or any(not k[2] for k in group)
                    or any(not j["units"] for j in job_rows.values())
                ):
                    reasons.append("incomplete or mixed job workload")
                    break
            if signature(before, c) != signature(after, c):
                reasons.append("prices changed")
            if degraded(x, y) or any(degraded(previous[j], current[j]) for j in common):
                reasons.append("service degraded")
        out.append(
            dict(
                currency=c,
                before_list=x["list_cost"] if x else None,
                after_list=y["list_cost"] if y else None,
                before_p95=x["p95_seconds"] if x else None,
                after_p95=y["p95_seconds"] if y else None,
                comparable=not reasons,
                reasons=reasons,
                list_cost_reduction=x["list_cost"] - y["list_cost"]
                if x and y and not reasons
                else None,
            )
        )
    return out
