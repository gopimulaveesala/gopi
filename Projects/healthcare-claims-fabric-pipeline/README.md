# Automated Healthcare Claims & Revenue Leakage Pipeline

An end-to-end **Microsoft Fabric + Power BI** portfolio project that ingests messy
hospital claims data, enforces automated data-quality checks with a quarantine
layer (no silent drops), models a Gold star schema, and serves an executive
revenue-leakage dashboard via **Direct Lake**.

**Skills demonstrated:** Microsoft Fabric Lakehouse · PySpark notebooks · Delta
Lake MERGE/SCD Type 2 · Data Pipelines · SQL Analytics Endpoint (T-SQL) ·
Direct Lake semantic modelling · DAX (PL-300) · data-quality engineering

## Business problem

Hospitals lose revenue when claims are rejected, partially paid, or stuck in
reconciliation — and finance teams often can't see *where* the leakage is
because source data is duplicated, incomplete, and inconsistently coded.
This pipeline makes leakage measurable by department, status, and month,
while quarantining bad records with auditable failure reasons instead of
silently dropping them.

## Architecture (Medallion)

```text
MySQL OLTP (optional) ──Copy activity + On-Prem Gateway──┐
                                                          ▼
CSV drop ──► Files/raw/<date>/ ──► BRONZE  lh_healthcare_bronze
                                   raw Delta + _run_id/_ingested_at/_source_system
                                          │  nb_02: DQ checks, dept canonicalisation
                                          ▼
                                   SILVER  lh_healthcare_silver
                                   clean Delta (idempotent MERGE)
                                   + quarantine_claims / quarantine_payments
                                          │  nb_03: star schema, SCD2 patient dim
                                          ▼
                                   GOLD    lh_healthcare_gold
                                   fact_claims · dim_patient · dim_department · dim_date
                                          │
                          ┌───────────────┴────────────────┐
                          ▼                                ▼
                 SQL Analytics Endpoint          Power BI Direct Lake
                 (T-SQL audit queries)           sm_healthcare_claims → 2 report pages
```

Orchestrated daily by Data Pipeline `pl_healthcare_claims_daily`
(parameters, retries, failure alerts — see `docs/pipeline_orchestration.md`).

## Key data-quality checks (Silver)

| Check | Failure reason |
|---|---|
| Duplicate `claim_id` | `DUPLICATE_CLAIM_ID` |
| Null claim / insurance ID | `NULL_CLAIM_ID`, `NULL_INSURANCE_ID` |
| Claimed/paid amount ≤ 0 | `INVALID_CLAIMED_AMOUNT`, `INVALID_PAID_AMOUNT` |
| Future service/payment date | `FUTURE_OR_NULL_SERVICE_DATE`, … |
| Claim dated before service | `CLAIM_BEFORE_SERVICE` |
| Orphan patient/lab/claim FK | `ORPHAN_PATIENT_FK`, `ORPHAN_LAB_FK`, … |
| Department variants (`ER`, `ORTHO`, `Cardio`) | canonicalised, not quarantined |

Failed rows land in `quarantine_claims` with `failure_reason`, `run_id`,
`quarantined_at`. Clean rows load via Delta **MERGE** — reruns are idempotent.

## Trade-offs

- **Direct Lake vs Import vs DirectQuery:** Direct Lake reads Delta files
  directly — Import-like speed with no refresh schedule and no data duplication.
  Import would be simpler but stale between refreshes; DirectQuery is always
  fresh but slower under concurrency. Direct Lake needs Fabric capacity and
  Delta/Parquet layout discipline (no unsupported column types).
- **MySQL source vs CSV drop:** MySQL + On-Premises Data Gateway mirrors a real
  hospital OLTP and enables incremental extracts, at the cost of gateway
  management. CSV drops are simpler for a portfolio/demo and land identically
  in Bronze, so downstream logic is unchanged.
- **Gold full rebuild vs incremental MERGE:** Gold is derived from Silver (the
  system of record), so a full rebuild is simpler and self-healing at this
  scale; fact MERGE would be the next step at 100M+ rows.
- **Quarantine vs drop:** quarantining preserves auditability and lets source
  teams fix and replay rows; the cost is extra storage and a DQ monitor to watch.

## Live deployment results (Microsoft Fabric, Dec 2026)

Deployed and run end-to-end in a Fabric trial workspace
(`ws-healthcare-claims-analytics`):

| Layer | Result |
|---|---|
| Bronze | patients 1,200 · lab_results 5,200 · claims 5,364 · payments 3,703 |
| Silver | claims 4,643 clean + **721 quarantined** · payments 2,857 clean + 846 quarantined |
| Gold | `fact_claims` 4,643 · `dim_patient` 1,200 (SCD2) · `dim_department` · `dim_date` |
| Pipeline | `pl_healthcare_claims_daily` (Bronze → Silver → Gold, parameters, validated) |
| Semantic model | `sm_healthcare_claims` (Direct Lake, 4 relationships, 11 DAX measures) |
| Report | `rpt_revenue_leakage_overview` — Executive + DQ Monitor pages |

### Sample insights (synthetic data)

- **₹34.6 crore claimed vs ₹17.7 crore collected — ₹16.9 crore (48.9%)
  revenue leakage**; collection rate 51.1%, average settlement 40.3 days.
- Claim status: Approved 54.8% · Rejected 15.7% · Pending 14.8% ·
  Partially Paid 14.7%.
- Neurology has the highest leakage (₹29.1M, 50.2% of claimed);
  Pathology the lowest (47.7%).
- Quarantine rate 13.4% of claims; top failure reasons: future service
  dates (154), duplicate claim IDs (147), null insurance IDs (146),
  orphan patient FKs (142), invalid claimed amounts (115).
- Department name variants (24 raw spellings → 6 canonical) would fragment
  leakage reporting without Silver canonicalisation.

> Note: schema-enabled Fabric Lakehouses require the `.dbo` schema prefix in
> Spark table references (e.g. `lh_healthcare_bronze.dbo.claims`) — handled
> in the notebooks in this repo.

## Deployment steps

1. Create Fabric workspace `ws-healthcare-claims-analytics` on a Fabric capacity.
2. Create Lakehouses `lh_healthcare_bronze`, `lh_healthcare_silver`, `lh_healthcare_gold`.
3. Generate data: `python notebooks/00_generate_source_data.py --out data/raw`
   (or `--mysql` after running `sql/mysql_source_setup.sql`), then upload CSVs
   to `lh_healthcare_bronze/Files/raw/<yyyy-MM-dd>/`.
4. Import notebooks `01`–`03`, attach the matching default Lakehouse to each, run in order.
5. Build pipeline `pl_healthcare_claims_daily` per `docs/pipeline_orchestration.md`; schedule daily.
6. Run audit queries from `sql/03_gold_star_schema.sql` in the Gold SQL Analytics Endpoint.
7. Create the Direct Lake semantic model and reports per `docs/powerbi_guide.md`.
8. Connect the workspace to this GitHub repo (Git integration) for version control.

## Repository layout

See `docs/workspace_structure.md` for Fabric item naming and the full repo tree.
