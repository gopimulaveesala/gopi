# Step 1 — Workspace & GitHub Structure

## Microsoft Fabric workspace

Workspace name: `ws-healthcare-claims-analytics` (assign to a Fabric capacity; use separate Dev/Test/Prod workspaces in a real deployment, e.g. `ws-hc-claims-dev`).

| Item type | Name | Purpose |
|---|---|---|
| Lakehouse | `lh_healthcare_bronze` | Raw Delta tables, exactly as received |
| Lakehouse | `lh_healthcare_silver` | Cleansed/validated Delta tables + `quarantine_claims` |
| Lakehouse | `lh_healthcare_gold` | Star schema (Delta), served via SQL Analytics Endpoint |
| Warehouse (optional) | `wh_healthcare_gold` | Alternative Gold store if you prefer T-SQL DDL/DML |
| Notebook | `nb_00_generate_source_data` | Synthetic data generator (demo only) |
| Notebook | `nb_01_bronze_ingestion` | CSV/MySQL extract → Bronze Delta |
| Notebook | `nb_02_silver_clean_and_quarantine` | DQ checks, quarantine, idempotent MERGE |
| Notebook | `nb_03_gold_modeling` | Star schema build (SCD2 patient dim) |
| Data Pipeline | `pl_healthcare_claims_daily` | Orchestrates 01 → 02 → 03, parameters + failure alerts |
| Semantic Model | `sm_healthcare_claims` | Direct Lake model on Gold |
| Report | `rpt_revenue_leakage_overview` | Page 1: Executive leakage overview |
| Report | `rpt_pipeline_health_dq` | Page 2: Pipeline health & DQ monitor |

Naming convention: `<type-prefix>_<domain>_<purpose>`, lowercase snake_case for data items, so lineage and Git sync stay readable.

Raw files land in the Bronze Lakehouse under `Files/raw/<table>/yyyy-MM-dd/<table>.csv`.

## GitHub repository layout

```text
healthcare-claims-fabric/
├── README.md
├── docs/
│   ├── workspace_structure.md      # this file
│   ├── architecture.md             # medallion flow, trade-offs
│   └── powerbi_guide.md            # Direct Lake + DAX + report blueprint
├── notebooks/
│   ├── 00_generate_source_data.py
│   ├── 01_bronze_ingestion.py
│   ├── 02_silver_clean_and_quarantine.py
│   └── 03_gold_modeling.py
├── sql/
│   ├── mysql_source_setup.sql      # optional OLTP source DDL
│   └── 03_gold_star_schema.sql     # Gold DDL + audit queries
├── data/
│   └── raw/                        # generated CSVs (gitignored in real repos)
└── .gitignore
```

In Fabric, connect the workspace to this repo (Workspace settings → Git integration) so notebooks/pipelines version alongside the docs. Keep generated data and secrets out of Git.
