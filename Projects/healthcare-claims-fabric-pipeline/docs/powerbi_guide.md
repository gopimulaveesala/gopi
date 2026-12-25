# Step 6 — Power BI Semantic Model & Dashboard Blueprint

## Connect (Direct Lake)

1. In the Fabric workspace, open `lh_healthcare_gold` → **New semantic model**.
2. Select `fact_claims`, `dim_patient`, `dim_department`, `dim_date`, `quarantine_claims`.
   Name it `sm_healthcare_claims`. This creates a **Direct Lake** model: Power BI reads
   Delta files directly — no import refresh, near-DirectQuery freshness at Import speed.
   (Fallback: Power BI Desktop → Get Data → SQL Analytics Endpoint → DirectQuery.)
3. Relationships (single-direction, dim → fact):
   - `dim_patient[patient_key]` → `fact_claims[patient_key]`
   - `dim_department[department_key]` → `fact_claims[department_key]`
   - `dim_date[date_key]` → `fact_claims[claim_date_key]` (active);
     `dim_date[date_key]` → `fact_claims[service_date_key]` (inactive, use `USERELATIONSHIP`)
4. Mark `dim_date` as the date table. Hide key columns; format amounts as ₹.

## DAX measures

```dax
Total Claimed Amount = SUM ( fact_claims[claimed_amount] )
Total Paid Amount = SUM ( fact_claims[paid_amount] )
Total Revenue Leakage = [Total Claimed Amount] - [Total Paid Amount]
Leakage % = DIVIDE ( [Total Revenue Leakage], [Total Claimed Amount] )
Total Claims = COUNTROWS ( fact_claims )
Claim Rejection Rate % =
    DIVIDE ( CALCULATE ( [Total Claims], fact_claims[claim_status] = "Rejected" ), [Total Claims] )
Avg Settlement Days = AVERAGE ( fact_claims[settlement_days] )
Quarantined Rows = COUNTROWS ( quarantine_claims )
Quarantine Rate % = DIVIDE ( [Quarantined Rows], [Total Claims] + [Quarantined Rows] )
MoM Leakage Trend =
    VAR CurrentMonth = [Total Revenue Leakage]
    VAR PrevMonth = CALCULATE ( [Total Revenue Leakage], DATEADD ( dim_date[date], -1, MONTH ) )
    RETURN DIVIDE ( CurrentMonth - PrevMonth, PrevMonth )
```

## Report pages

### Page 1 — Executive Revenue Leakage Overview (`rpt_revenue_leakage_overview`)
- KPI cards: Total Claimed, Total Paid, Total Revenue Leakage, Leakage %, Claim Rejection Rate %
- Bar chart: Leakage by Department (sorted desc, data labels in ₹ lakh)
- Line chart: Leakage % by `dim_date[year_month]` with MoM Leakage Trend tooltip
- Matrix: Department × Claim Status → Leakage (conditional formatting)
- Slicers: Year-Month, Department, Claim Status

### Page 2 — Pipeline Health & Data Quality Monitor (`rpt_pipeline_health_dq`)
- KPI cards: Quarantined Rows, Quarantine Rate %, Avg Settlement Days
- Bar chart: Quarantined rows by `failure_reason` (latest `run_id` slicer)
- Table: quarantined claims detail (claim_id, department, claimed_amount, failure_reason)
- Line chart: Quarantine Rate % trend by run date — set a **data alert** above 15%
- Slicers: run_id, failure_reason
