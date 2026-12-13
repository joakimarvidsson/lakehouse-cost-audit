# Lakehouse Cost Audit

[![Audit checks](https://github.com/joakimarvidsson/lakehouse-cost-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/joakimarvidsson/lakehouse-cost-audit/actions/workflows/ci.yml)

**Spend fell from USD 2,000 to USD 1,080. How much did the team actually save?** In this synthetic example the answer is unknown. Some shared compute lacks workload measurements. A lower bill alone cannot show that the team delivered the same work at the same service level.

A local, read-only CLI for reviewing scoped Databricks billing exports. It reconciles signed quantities with effective list rates, separates overlapping opportunities and gives the operator a validation and rollback plan. The tool never connects to a workspace.

[Sample dashboard source](reports/demo/index.html) · [Findings](reports/demo/findings.csv) · [Comparison](reports/demo/comparison.json) · [Audit design and assumptions](docs/architecture.md)

## New in v0.2

[Review an inference spike and diagnose SQL pressure](docs/workloads.md) or [inspect nine synthetic findings](https://joakimarvidsson.github.io/research/#finops). Use a fresh output directory. The second command checks scoped monthly totals for AWS, BigQuery and Snowflake against example statements.

```sh
uv run lakehouse-cost-audit review --out .local/review --reduction 0.10
uv run lakehouse-cost-audit reconcile examples/monthly
```

Open `.local/review/index.html` and print to PDF. An optional `--pdf` flag uses a locally installed WeasyPrint executable. No cloud queries or configuration changes are made.

## Run the demonstration

Use Python 3.12–3.14 and uv. The first sync needs the locked packages or a populated cache. Subsequent runs work offline.

```sh
git clone https://github.com/joakimarvidsson/lakehouse-cost-audit.git
cd lakehouse-cost-audit
uv sync --locked
uv run lakehouse-cost-audit demo --out .local/demo
```

Open `.local/demo/index.html` in a browser. Expand a finding to inspect its evidence. The healthy control is under `.local/demo/healthy/`. Every output path must be new to protect prior results.

| Synthetic input | Audit result |
|---|---|
| 8 billing rows, including a retraction and restatement | 1,000 DBU at USD 2 per DBU, zero reconciliation difference |
| Illustrative contract rate of USD 1.50 | USD 1,500 contract estimate, kept separate |
| Four successful daily runs | USD 350 per success, USD 0.35 per unit, p95 duration 100 seconds |
| Retry and low utilization on the same run | Only the larger modeled exposure receives credit |
| Incomplete workload coverage | No whole-account savings claim |

## Test an export

Start with the [input contract](docs/architecture.md) and [read-only SQL](sql/export.sql). Scope and mask exports in your own environment. Keep input files and reports outside Git. The commands below use only the bundled synthetic records.

```sh
uv run lakehouse-cost-audit validate reports/demo/inputs
uv run lakehouse-cost-audit audit reports/demo/inputs --out .local/snapshot
uv run lakehouse-cost-audit report .local/snapshot/audit.json --out .local/render
uv run lakehouse-cost-audit compare reports/demo/inputs reports/demo/healthy/inputs --out .local/change.json
```

Missing, duplicate or ambiguous matched rates return status 2 and identify affected records. Invalid schemas, duplicate identifiers and invalid quantities stop processing. The report command accepts locally generated audit JSON. For a pricing error it preserves the evidence in audit.json, returns status 2 and skips the dashboard. Monetary values are decimal strings. Keep zero separate from unavailable values.

## When to withhold a reduction

Suppose one job slows from 100 to 280 seconds at p95 while another stays at 300 seconds. The combined p95 can remain unchanged even when service deteriorates. The comparison withholds the reduction if p95 rises or success rate falls for any matched job or the overall currency group. Each job must have positive successful output, a single known workload and matching volume. Split mixed jobs into consistent scopes before comparing.

## Evidence boundary

The test suite validates the implementation against synthetic exports. No live Databricks query, customer invoice or cloud savings has been verified. Test on a permitted, pseudonymized export and independently reconcile costs before using findings operationally. No cluster or job changes occur here.

```sh
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src tests
```

[MIT licence](LICENSE). Independent project with no Databricks affiliation.
