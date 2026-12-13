-- Independent templates. Run only the relevant SELECT in an authorized environment.
-- Substitute the approved, scoped export view. Do not union unlike cost bases.
-- AWS CUR 2.0 in Athena. Unblended amounts, UTC usage month.
SELECT 'aws' AS provider, date_format(line_item_usage_start_date,'%Y-%m') AS period,
  line_item_currency_code AS currency, coalesce(nullif(line_item_product_code,''),'unclassified') AS service,
  CASE WHEN count(line_item_unblended_cost)=count(*) THEN sum(cast(line_item_unblended_cost AS decimal(30,10))) END AS amount
FROM scoped_cur2 GROUP BY 1,2,3,4;

-- Google Cloud billing export, BigQuery service only, invoice month. Sum credits
-- per record before grouping to avoid multiplying cost by the number of credits.
SELECT 'bigquery' AS provider, FORMAT_DATE('%Y-%m',PARSE_DATE('%Y%m',invoice.month)) AS period,
  currency, COALESCE(sku.id,'unclassified') AS service,
  IF(COUNT(cost)=COUNT(*),SUM(CAST(cost AS NUMERIC) +
      IFNULL((SELECT SUM(CAST(c.amount AS NUMERIC)) FROM UNNEST(credits) c),0)),NULL) AS amount
FROM scoped_billing_export WHERE service.description='BigQuery'
GROUP BY 1,2,3,4;

-- Snowflake organization usage, scoped view of USAGE_IN_CURRENCY_DAILY.
SELECT 'snowflake' AS provider, TO_CHAR(usage_date,'YYYY-MM') AS period,
  currency, COALESCE(service_type,'unclassified') AS service,
  IFF(COUNT(usage_in_currency)=COUNT(*),SUM(usage_in_currency),NULL) AS amount
FROM scoped_usage_in_currency_daily GROUP BY 1,2,3,4;
