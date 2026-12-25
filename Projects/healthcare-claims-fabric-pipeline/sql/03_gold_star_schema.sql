-- 03_gold_star_schema.sql
-- Run in the lh_healthcare_gold SQL Analytics Endpoint (T-SQL, read-only over Delta).
-- Tables are built by notebooks/03_gold_modeling.py; if you use wh_healthcare_gold
-- (Warehouse) instead, the same star schema applies with CREATE TABLE DDL there.

-- 1) Revenue leakage by department
SELECT d.department_name,
       COUNT(*)                              AS claims,
       SUM(f.claimed_amount)                 AS claimed,
       SUM(f.paid_amount)                    AS paid,
       SUM(f.revenue_leakage)                AS leakage,
       100.0 * SUM(f.revenue_leakage)
             / NULLIF(SUM(f.claimed_amount), 0) AS leakage_pct
FROM fact_claims f
JOIN dim_department d ON d.department_key = f.department_key
GROUP BY d.department_name
ORDER BY leakage DESC;

-- 2) Top quarantine failure reasons (latest run)
SELECT failure_reason, COUNT(*) AS rows_quarantined
FROM quarantine_claims
WHERE run_id = (SELECT MAX(run_id) FROM quarantine_claims)
GROUP BY failure_reason
ORDER BY rows_quarantined DESC;

-- 3) Reconciliation lag: avg settlement days by claim month
SELECT dt.year_month,
       COUNT(*)                     AS settled_claims,
       AVG(CAST(f.settlement_days AS FLOAT)) AS avg_settlement_days,
       SUM(CASE WHEN f.settlement_days > 60 THEN 1 ELSE 0 END) AS settled_after_60d
FROM fact_claims f
JOIN dim_date dt ON dt.date_key = f.claim_date_key
WHERE f.settlement_days IS NOT NULL
GROUP BY dt.year_month
ORDER BY dt.year_month;

-- 4) Claim status funnel with leakage concentration
SELECT claim_status,
       COUNT(*)               AS claims,
       SUM(claimed_amount)    AS claimed,
       SUM(revenue_leakage)   AS leakage
FROM fact_claims
GROUP BY claim_status
ORDER BY leakage DESC;
