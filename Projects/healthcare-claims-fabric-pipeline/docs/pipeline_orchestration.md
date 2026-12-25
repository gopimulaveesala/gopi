# Pipeline orchestration — `pl_healthcare_claims_daily`

## Activities (in order, each `On success` → next)

1. **Copy_MySQL_to_Raw** *(optional, only for the MySQL source)*
   Copy activity: MySQL (via On-Premises Data Gateway) → `lh_healthcare_bronze` `Files/raw/@{formatDateTime(pipeline().TriggerTime,'yyyy-MM-dd')}/`.
   Skip this activity entirely for the CSV-drop variant.
2. **NB_01_Bronze_Ingestion** — Notebook activity → `nb_01_bronze_ingestion`
   Parameters: `run_id = @pipeline().RunId`, `source_system = csv_drop` (or `mysql_oltp`),
   `load_date = @formatDateTime(pipeline().TriggerTime,'yyyy-MM-dd')`.
3. **NB_02_Silver_Clean_Quarantine** — Notebook activity → `nb_02_silver_clean_and_quarantine`
   Parameter: `run_id = @pipeline().RunId`.
4. **NB_03_Gold_Modeling** — Notebook activity → `nb_03_gold_modeling` (Step 5).

## Parameters & scheduling

- Pipeline parameters: `load_date` (string, default today), `source_system` (string).
- Schedule trigger: daily 02:00 IST, after the hospital OLTP extract window.
- Retry: 2 retries, 10-minute interval on notebook activities (MERGE makes retries safe).

## Failure alerts

- Add a **Web / Teams / Outlook activity** on the `On failure` path of each notebook
  activity, sending: pipeline name, RunId, failed activity, and error message
  (`@activity('NB_02_Silver_Clean_Quarantine').Error.Message`).
- Or enable workspace **Data Activator / pipeline failure notifications** in Fabric
  monitoring hub settings for email alerts without extra activities.
- A DQ spike alert (quarantine rate above threshold) is covered in Step 6 via a
  Power BI data alert on the Quarantine Rate % measure.
