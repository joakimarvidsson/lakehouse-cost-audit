"""Diagnostics for one complete UTC month per workload, with trailing baselines."""

import csv
import json
import subprocess
from decimal import Decimal as D
from pathlib import Path
from statistics import median

from .engine import amount, calculate, group, quotient
from .ledger import Row, indexed, load, number
from .report import esc

GRAIN = "workspace_id resource workload list_currency"
MEASURES = "coverage queries scanned_gib spill_gib queue_share gpu_busy tokens requests"
FIELDS = ["period", *GRAIN.split(), *MEASURES.split()]


def telemetry(folder: Path) -> dict[tuple[str, ...], Row]:
    path = folder / "performance.csv"
    if path.is_symlink():
        raise ValueError("Linked telemetry")
    if not path.exists():
        return {}
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != FIELDS:
            raise ValueError("Unexpected performance.csv header")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("Invalid telemetry width")
            k = tuple(row[f] for f in FIELDS[:5])
            if k in result or not all(k):
                raise ValueError("Missing or duplicate telemetry key")
            metrics: Row = {}
            for name in MEASURES.split():
                if not row[name]:
                    continue
                value = number(row[name])
                if value < 0 or (name in {"gpu_busy", "coverage", "queue_share"} and value > 1):
                    raise ValueError(f"Invalid {name}")
                if name in {"queries", "tokens", "requests"} and value != int(value):
                    raise ValueError("Expected integer count")
                metrics[name] = value
            result[k] = metrics
    return result


def month(value: str) -> int:
    year, m = map(int, value.split("-"))
    return 12 * year + m


def review(folder: Path, reduction: D, synthetic: bool = False) -> Row:
    if not reduction.is_finite() or not 0 <= reduction <= 1:
        raise ValueError("Reduction must lie between 0 and 1")
    tables = load(folder)
    indexed(tables["usage"], "record_id")
    periods: dict[str, list[Row]] = {}
    for row in tables["usage"]:
        periods.setdefault(row["usage_end_time"].strftime("%Y-%m"), []).append(row)
    allocations: list[Row] = []
    for batch in periods.values():
        scope = {k: v for k, v in tables.items() if k.endswith("_prices")}
        ledger = calculate({**scope, "usage": batch}, synthetic)
        if not ledger["valid"]:
            raise ValueError("Resolve unmatched pricing before review")
        allocations.extend(ledger["allocations"])
    signals = telemetry(folder)
    if not periods:
        raise ValueError("No usage records")
    # Corrections can remove every allocation in the most recent input period.
    latest = max(periods)
    missing = []
    observations = []
    for key, items in sorted(group(allocations, GRAIN).items()):
        history = group(items, "period")
        last_seen = max(history)[0]
        if last_seen != latest:
            missing.append(dict(zip(GRAIN.split(), key, strict=True)) | {"last_seen": last_seen})
        prev: dict[int, D] = {}
        for (period,), batch in sorted(history.items()):
            cost = amount(batch)
            t = month(period)
            prior = [prev[i] for i in range(t - 3, t) if i in prev]
            baseline = median(prior) if len(prior) == 3 else None
            prev[t] = cost
            metrics = signals.pop((period, *key), {})
            complete = metrics.get("coverage") == 1
            flags = []
            if baseline is not None and cost > baseline * D("1.5"):
                flags.append(
                    "Compare input volume, SKU rates and retry counts before acting on the spend increase."
                )
            ratios: Row = {}
            if complete:
                if metrics.get("queries", 0) > 0:
                    ratios["per_query"] = cost / metrics["queries"]
                    if metrics.get("scanned_gib", 0) / metrics["queries"] >= 10:
                        flags.append(
                            "Inspect large scans. Test partition predicates and column projection on an isolated copy."
                        )
                    if metrics.get("spill_gib", 0) > 0:
                        flags.append(
                            "Inspect shuffle spill. Check join cardinality and pre-aggregate before increasing memory."
                        )
                    if metrics.get("queue_share", 0) >= D("0.2"):
                        flags.append(
                            "Check peak concurrency. Stagger scheduled queries before adding capacity."
                        )
                if "gpu_busy" in metrics and metrics["gpu_busy"] < D("0.3"):
                    flags.append(
                        "Test smaller GPU replicas or request batching under the same latency target."
                    )
                if metrics.get("tokens", 0) > 0:
                    ratios["per_million_tokens"] = cost * 1000000 / metrics["tokens"]
                if metrics.get("requests", 0) > 0:
                    ratios["per_thousand_requests"] = cost * 1000 / metrics["requests"]
            observations.append(
                dict(zip(GRAIN.split(), key, strict=True))
                | dict(
                    period=period,
                    cost=cost,
                    baseline=baseline,
                    relative_change=quotient(cost - baseline, baseline)
                    if baseline is not None
                    else None,
                    telemetry=metrics,
                    complete=complete,
                    unit_costs=ratios,
                    actions=flags,
                    scenario_cost=cost * (1 - reduction),
                )
            )
    if signals:
        raise ValueError("Telemetry without a matching billable workload")
    if not observations:
        raise ValueError("No positive usage")
    return dict(
        synthetic=synthetic,
        reduction=reduction,
        observations=observations,
        latest_period=latest,
        missing_workloads=missing,
    )


def render_review(data: Row) -> str:
    title = "Synthetic demonstration" if data["synthetic"] else "Local analysis"
    rows = data["observations"]
    last = data["latest_period"]
    parts = [
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Workload review</title><style>
@page {{size:A4;margin:18mm;@bottom-right{{content:counter(page)}}}}
body{{max-width:920px;margin:auto;padding:24px;color:#153738;background:#fafbf9;font:16px/1.5 system-ui}}
h1{{font-size:2.3em;line-height:1.12;letter-spacing:-.035em}}h2{{font-size:1.15em}}
header{{border-bottom:2px solid #007966;padding-bottom:1em}}section{{border-left:4px solid #008674;padding:.3em 1em;background:white;margin:1em 0;break-inside:avoid;overflow-wrap:anywhere}}
small{{color:#426263}}strong{{color:#005e51}}@media print{{body{{font:10pt/1.4 sans-serif;padding:0}}button{{display:none}}}}
</style><header><b>{title} · {esc(last)} UTC</b></header>
<h1>Which workloads warrant a closer look?</h1>
<p>List cost and a sensitivity scenario for {data["reduction"]:.1%} less metered usage at fixed rates. No change in service quality or actual savings has been established. Baseline is the median of three preceding consecutive months.</p>"""
    ]
    if not any(r["period"] == last for r in rows):
        parts.append(
            "<p><strong>No positive net usage in this period.</strong> Check corrections and export coverage before comparing spend.</p>"
        )
    if data["missing_workloads"]:
        parts.append(
            "<h2>Previously billed workloads absent this month</h2><p>Check for incomplete exports, reversals or retired resources. No savings inferred.</p><ul>"
        )
        for entry in data["missing_workloads"]:
            label = " / ".join(esc(entry[field]) for field in GRAIN.split())
            parts.append(f"<li>{label} · last billed {esc(entry['last_seen'])}</li>")
        parts.append("</ul>")
    for row in rows:
        if row["period"] != last:
            continue
        cost = row["cost"]
        baseline = row["baseline"]
        currency = esc(row["list_currency"])
        parts.append(
            f"""<section><h2>{esc(row["workspace_id"])} / {esc(row["resource"])} · {esc(row["workload"])}</h2>
<strong>{currency} {cost:,.2f}</strong> · Scenario {currency} {row["scenario_cost"]:,.2f} · Baseline """
            + (f"{currency} {baseline:,.2f}" if baseline is not None else "unavailable")
        )
        if not row["complete"]:
            parts.append("<p>Incomplete telemetry. Unit costs withheld.</p>")
        for key, val in row["unit_costs"].items():
            parts.append(f"<p>{currency} {val:,.4f} {esc(key.replace('_', ' '))}</p>")
        if row["telemetry"]:
            parts.append(
                "<p><small>"
                + " · ".join(
                    f"{esc(k.replace('_', ' '))} {esc(v)}" for k, v in row["telemetry"].items()
                )
                + "</small></p>"
            )
        for action in row["actions"]:
            parts.append(f"<p>{esc(action)}</p>")
        parts.append("</section>")
    parts.append(
        "<h2>Decision rule</h2><p>Test one change at a time. Compare equivalent completed units, result correctness, error rate and p95 duration. Restore the prior configuration if any guardrail fails. Review earlier periods and missing workloads in review.json.</p></html>"
    )
    return "".join(parts)


def publish_review(data: Row, out: Path, pdf: bool) -> None:
    out.mkdir(parents=True, exist_ok=False)
    (out / "review.json").write_text(json.dumps(data, default=str, indent=2) + "\n")
    html = out / "index.html"
    html.write_text(render_review(data))
    if pdf:
        subprocess.run(
            ["weasyprint", str(html.resolve()), str((out / "executive.pdf").resolve())],
            check=True,
            timeout=60,
        )
