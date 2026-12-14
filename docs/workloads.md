# What changed in the bill?

Suppose the monthly inference line doubles. Start with quantity and price. Then ask whether requests, output volume or response latency changed. Reducing replicas on the basis of average GPU utilization alone can make an otherwise healthy service miss its latency target.

## Four-month synthetic control

Run `uv run lakehouse-cost-audit review --out .local/review`. Add `--pdf` if WeasyPrint is installed, or print the self-contained HTML to PDF. The default is a generated example. For authorized exports supply a directory before the options. Only run the PDF renderer on trusted inputs. The CLI never connects to an account.

| Workload | Last month | Previous three months, median | Unit economics |
|---|---:|---:|---|
| Inference | USD 800 | USD 420 | USD 20 per million tokens, USD 4 per thousand requests |
| SQL | USD 230 | USD 210 | USD 2.30 per query |

The inference line is 90.5% above its baseline, with 18% GPU busy time in this simulation. Test batching against the same request mix, throughput and p95 latency before changing replicas. The reporting line shows 16 GiB scanned per query, spill and queue pressure. Test pruning before changing capacity. A rewrite is acceptable only if it returns equivalent results, including nulls and duplicate counts. Revert if error rates, spill or latency worsen.

## Inputs and assumptions

Use one account and complete UTC usage-end months. Supply the same usage and list price files as the core audit, including historical price intervals. The review runs each monthly ledger independently. Include all corrections and avoid duplicate record IDs. Use stable resource and workspace aliases. Omit optional run and inventory tables from this review. The original single-month audit still supports them.

Optional `performance.csv` has the following header, also generated in the demo inputs.

```
period,workspace_id,resource,workload,list_currency,coverage,queries,scanned_gib,spill_gib,queue_share,gpu_busy,tokens,requests
```

Use YYYY-MM, denominators for exactly the corresponding usage scope, aggregate query counts, scanned and spilled GiB, fractions from zero to one and whole token/request counts. Leave unknown measures blank. Supply a single row per period, workspace, resource, workload and currency. Never include raw SQL, customer text, prompts or user names. Coverage below one suppresses unit costs and telemetry advice. Missing months suppress the trailing baseline. The executive view uses the latest UTC usage-end month in the export, including a month fully offset by corrections. It lists previously billed workloads absent from that month and the last month they had positive net usage. A missing workload can reflect a reversal, retirement or incomplete data. The report cannot detect a month missing entirely from the export. The JSON retains all observations.

The spend flag triggers above 1.5 times the trailing three-month median. The diagnostic thresholds are 10 GiB per query, any spill, at least 20% queue share, and GPU busy below 30%. These are transparent screening heuristics. The scenario flag `--reduction 0.10` scales measured usage at constant list rates. It does not model commitments, minimum charges, volume changes or elasticity. Never add it to the separate recommendation ranges.

## Other platforms

[Read-only SQL templates](../sql/monthly.sql) map three pre-scoped exports to the same monthly layout. Replace the scoped views inside the authorized environment. The templates have not been run on live platforms. Query execution may incur charges. The local examples require no account.

- [AWS CUR 2.0](https://docs.aws.amazon.com/cur/latest/userguide/table-dictionary-cur2-line-item.html) uses unblended line cost and the usage start month. Check credits, tax, discounts and amortization separately.
- [Google Cloud Billing](https://docs.cloud.google.com/billing/docs/how-to/export-data-bigquery) uses BigQuery service costs plus signed credits in the invoice month. Scope the statement to the same service.
- [Snowflake organization usage](https://docs.snowflake.com/en/sql-reference/organization-usage/usage_in_currency_daily) uses daily usage in currency. Align adjustment treatment, region and account scope.

Run `uv run lakehouse-cost-audit reconcile examples/monthly`. Use separate statement totals in the [example format](../examples/monthly/statement.csv). Aggregate each signed service amount once. The controller keeps providers and currencies separate, rejects duplicate keys and flags unmatched scopes. Tolerances are one cent for USD, AUD, EUR and GBP, one yen for JPY and exact equality otherwise. Exit 2 indicates a reconciliation difference. Statements derived from the same rows only test arithmetic. Do not combine infrastructure and platform bills without checking for double counting.
