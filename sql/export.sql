-- Two read-only result sets for one approved account and workspace.
-- Set the SQL session timezone to UTC before running. Use ISO dates for
-- :from_utc (inclusive) and :until_utc (exclusive), one UTC end month.
-- Replace the named parameters with scoped values. Alias or mask identifiers
-- inside your approved environment. Never add raw identity or query text.
-- Export each SELECT independently. First result: usage.csv.
SELECT
  record_id,
  record_type,
  workspace_id,
  cloud,
  sku_name,
  usage_unit,
  date_format(usage_end_time, 'yyyy-MM-dd HH:mm:ss.SSSSSSXXX') AS usage_end_time,
  usage_quantity,
  coalesce(usage_metadata.cluster_id, usage_metadata.warehouse_id) AS resource,
  usage_metadata.job_id AS job,
  usage_metadata.job_run_id AS run,
  billing_origin_product AS workload,
  element_at(custom_tags, 'cost_center') AS tag,
  element_at(custom_tags, 'team') AS owner
FROM system.billing.usage
WHERE account_id = :account
  AND workspace_id = :workspace
  AND usage_end_time >= CAST(:from_utc AS TIMESTAMP)
  AND usage_end_time < CAST(:until_utc AS TIMESTAMP);

-- Second result: list_prices.csv. Keep exactly one currency per SKU.
SELECT
  cloud, sku_name, usage_unit, currency_code,
  date_format(price_start_time, 'yyyy-MM-dd HH:mm:ss.SSSSSSXXX') AS price_start_time,
  date_format(price_end_time, 'yyyy-MM-dd HH:mm:ss.SSSSSSXXX') AS price_end_time,
  pricing.effective_list.default AS rate
FROM system.billing.list_prices
WHERE account_id = :account
  AND currency_code = :currency
  AND price_start_time < CAST(:until_utc AS TIMESTAMP)
  AND (price_end_time IS NULL OR price_end_time > CAST(:from_utc AS TIMESTAMP));
