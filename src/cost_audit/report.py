"""Static local output. Never load third-party assets or interpolate raw inputs."""

import csv
import json
from html import escape
from pathlib import Path

from .ledger import Row


def esc(value: object) -> str:
    return escape(str(value)) if value is not None else "—"


def table(rows: list[Row], fields: str) -> str:
    keys = fields.split()
    head = "".join(f'<th scope="col">{k.replace("_", " ")}</th>' for k in keys)
    data = "".join("<tr>" + "".join(f"<td>{esc(r[k])}</td>" for k in keys) + "</tr>" for r in rows)
    return (
        f'<div tabindex="0"><table><thead><tr>{head}</tr></thead><tbody>{data}</tbody></table></div>'
        if rows
        else "<p>No records.</p>"
    )


def render(data: Row) -> str:
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lakehouse cost audit</title>
<style>
body{margin:auto;padding:4vw;max-width:1060px;background:#f7f8f4;color:#122e2e;font:16px/1.55 system-ui}
h1{font-size:clamp(32px,5vw,64px);line-height:1.1;letter-spacing:-.05em;margin:24px 0}h2{font-size:23px;margin:2rem 0 .7rem}
header{border-bottom:1px solid #81a397;padding-bottom:1rem;font-weight:650;letter-spacing:.08em;text-transform:uppercase}
section{display:flex;flex-wrap:wrap;background:#123c3a;color:white;padding:1.4rem;gap:2rem;border-radius:14px}
article{flex:auto}strong{display:block;font-size:clamp(25px,3vw,38px);color:#a1e7cb}
p{max-width:75ch}summary{font-weight:650;cursor:pointer}details{padding:1rem;background:white;margin:8px 0;border-left:4px solid #288065}
div{overflow:auto}table{border-collapse:collapse;width:100%;background:white}th,td{text-align:left;padding:10px;border-bottom:1px solid #ceddd5;white-space:nowrap}th{font-size:14px;text-transform:capitalize}a{color:inherit}
</style>"""
    ]
    parts.append(
        "<header>Lakehouse / "
        + ("Synthetic demonstration" if data["synthetic"] else "Local export")
        + "</header><main><h1>Where is spend avoidable?</h1>"
    )
    parts.append(
        "<p>List prices only. The modeled range assumes 25–75% recovery of the largest eligible exposure per allocation. It is a sensitivity test, not an invoice forecast or realized saving.</p>"
    )
    for t in data["totals"]:
        parts.append(f"""<section><article>List cost · {esc(t["currency"])}<strong>{t["list_cost"]:,.2f}</strong></article>
        <article>Modeled opportunity<strong>{t["modeled_low"]:,.2f} – {t["modeled_high"]:,.2f}</strong></article>
        <article>Measured runs<strong>{t["measured_runs"]}</strong></article></section>""")
    parts.append(
        "<h2>Workloads</h2>"
        + table(data["breakdowns"]["workload"], "workspace_id workload list_currency list_cost")
    )
    parts.append(
        "<h2>Review queue</h2><p>Expand a finding for its evidence and reversal plan. Overlapping opportunities receive no additional credit.</p>"
    )
    for r in sorted(data["findings"], key=lambda r: -r["high"] if len(data["totals"]) == 1 else 0):
        label = f"{esc(r['counterfactual'])} · {esc(r['resource'])} {esc(r['run'])}"
        money = (
            f"{esc(r['currency'])} {r['low']:,.2f} – {r['high']:,.2f}"
            if r["disposition"] == "modeled"
            else esc(r["disposition"])
        )
        parts.append(f"""<details><summary>{label} · {money}</summary>
        <p>{esc(r["owner"])} · {esc(r["workspace"])} · {esc(r["evidence"])} · {r["coverage"]:.0%} coverage · {r["confidence"]} confidence</p>
        <p><b>Risk</b> {esc(r["risk"])} &nbsp; <b>Validate</b> {esc(r["validation"])} &nbsp; <b>Rollback</b> {esc(r["rollback"])}</p></details>""")
    if not data["findings"]:
        parts.append("<p>No rules triggered. Verify coverage before drawing conclusions.</p>")
    for label, items, fields in [
        (
            "Job economics",
            data["jobs"],
            "workspace_id job currency list_cost cost_per_success cost_per_unit p95_seconds",
        ),
        (
            "Ledger reconciliation",
            data["reconciliation"],
            "period cloud sku_name usage_unit list_currency records quantity list_cost delta",
        ),
        (
            "Run coverage",
            data["totals"],
            "currency complete cost_per_success cost_per_unit p95_seconds",
        ),
        ("Contract rates", data["contract_totals"], "contract_currency contract_cost"),
        (
            "Separate supplied totals",
            data["external_totals"],
            "currency_code invoice cloud_infrastructure",
        ),
    ]:
        parts.append(f"<h2>{label}</h2>" + table(items, fields))
    parts.append(
        "<p>Run KPIs require complete attribution. A dash means insufficient data. Supplied totals are separate and never added to list cost.</p></main></html>"
    )
    return "\n".join(parts) + "\n"


def write_report(data: Row, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    (out / "audit.json").write_text(json.dumps(data, default=str, indent=2) + "\n")
    if not data["valid"]:
        return
    (out / "index.html").write_text(render(data))
    keys = [
        "rule",
        "owner",
        "resource",
        "workspace",
        "job",
        "run",
        "allocation",
        "currency",
        "evidence",
        "coverage",
        "confidence",
        "counterfactual",
        "risk",
        "validation",
        "rollback",
        "low",
        "high",
        "disposition",
    ]
    with (out / "findings.csv").open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        for row in data["findings"]:
            w.writerow(
                {
                    k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                    for k, v in row.items()
                }
            )
