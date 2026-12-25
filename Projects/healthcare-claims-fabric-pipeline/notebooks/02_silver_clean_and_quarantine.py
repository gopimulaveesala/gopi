"""
02_silver_clean_and_quarantine.py  (Fabric Notebook: nb_02_silver_clean_and_quarantine)
Bronze -> Silver with automated DQ checks. Failed claim rows are NEVER dropped:
they land in quarantine_claims with failure_reason, run_id, quarantined_at.
Clean rows load via Delta MERGE (upsert on business key), so re-running this
notebook is idempotent -- no duplicates, ever.

Attach lh_healthcare_silver as default; bronze/gold referenced by prefix.
"""
from datetime import date, datetime, timezone

from delta.tables import DeltaTable
from pyspark.sql import Window
from pyspark.sql import functions as F

run_id = "manual-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
BRONZE, SILVER = "lh_healthcare_bronze.dbo", "lh_healthcare_silver.dbo"  # schema-enabled Lakehouses need .dbo
TODAY = F.lit(date.today().isoformat()).cast("date")

# Messy department variants -> canonical name (extend as new variants appear)
DEPT_MAP = {
    "CARDIOLOGY": "Cardiology", "CARDIO": "Cardiology",
    "RADIOLOGY": "Radiology", "RADIOLOGY DEPT": "Radiology", "X-RAY": "Radiology",
    "PATHOLOGY": "Pathology", "LAB - PATHOLOGY": "Pathology",
    "ER": "Emergency", "EMERGENCY DEPT": "Emergency",
    "ORTHO": "Orthopedics", "ORTHOPAEDICS": "Orthopedics",
    "NEURO": "Neurology", "NEUROLOGY DEPT": "Neurology",
}


def canonical_dept(col):
    key = F.upper(F.trim(col))
    expr = F.initcap(F.trim(col))                      # default: title-cased value
    for variant, canonical in DEPT_MAP.items():
        expr = F.when(key == variant, F.lit(canonical)).otherwise(expr)
    return expr


def latest_bronze(table: str):
    """Only rows from the most recent ingestion run of a Bronze table."""
    df = spark.table(f"{BRONZE}.{table}")
    latest = df.agg(F.max("_run_id")).collect()[0][0]
    return df.filter(F.col("_run_id") == latest).drop("_run_id", "_ingested_at", "_source_system")


def merge_into(df, table: str, key: str) -> None:
    """Idempotent upsert. Creates the Silver table on first run."""
    target = f"{SILVER}.{table}"
    if not spark.catalog.tableExists(target):
        df.write.format("delta").saveAsTable(target)
        print(f"silver.{table}: created with {df.count():,} rows")
        return
    (DeltaTable.forName(spark, target).alias("t")
     .merge(df.alias("s"), f"t.{key} = s.{key}")
     .whenMatchedUpdateAll()
     .whenNotMatchedInsertAll()
     .execute())
    print(f"silver.{table}: MERGE complete, {spark.table(target).count():,} rows total")


# ---------------------------------------------------------------- patients / labs
patients = latest_bronze("patients").dropDuplicates(["patient_id"])
merge_into(patients, "patients", "patient_id")

labs = (latest_bronze("lab_results")
        .dropDuplicates(["lab_id"])
        .withColumn("department", canonical_dept(F.col("department_raw"))))
merge_into(labs, "lab_results", "lab_id")

# ---------------------------------------------------------------- claims DQ checks
claims = latest_bronze("claims").withColumn("department", canonical_dept(F.col("department_raw")))

# Uniqueness: keep first occurrence per claim_id, flag the rest as duplicates
w = Window.partitionBy("claim_id").orderBy(F.col("claim_date").asc_nulls_last())
claims = claims.withColumn("_rn", F.row_number().over(w))

patient_ids = patients.select(F.col("patient_id").alias("_pid"))
lab_ids = labs.select(F.col("lab_id").alias("_lid"))
claims = (claims.join(patient_ids, claims.patient_id == patient_ids._pid, "left")
                .join(lab_ids, claims.lab_id == lab_ids._lid, "left"))

# One failure_reason string listing every failed check (auditable, no silent drops)
reason = F.concat_ws("; ",
    F.when(F.col("_rn") > 1, "DUPLICATE_CLAIM_ID"),
    F.when(F.col("claim_id").isNull() | (F.trim("claim_id") == ""), "NULL_CLAIM_ID"),
    F.when(F.col("insurance_id").isNull() | (F.trim("insurance_id") == ""), "NULL_INSURANCE_ID"),
    F.when(F.col("claimed_amount").isNull() | (F.col("claimed_amount") <= 0), "INVALID_CLAIMED_AMOUNT"),
    F.when(F.col("service_date").isNull() | (F.col("service_date") > TODAY), "FUTURE_OR_NULL_SERVICE_DATE"),
    F.when(F.col("claim_date") < F.col("service_date"), "CLAIM_BEFORE_SERVICE"),
    F.when(F.col("_pid").isNull(), "ORPHAN_PATIENT_FK"),
    F.when(F.col("_lid").isNull(), "ORPHAN_LAB_FK"),
)
claims = claims.withColumn("failure_reason", reason)

clean_claims = claims.filter(F.col("failure_reason") == "").drop("_rn", "_pid", "_lid", "failure_reason")
quarantine = (claims.filter(F.col("failure_reason") != "")
              .drop("_rn", "_pid", "_lid")
              .withColumn("run_id", F.lit(run_id))
              .withColumn("quarantined_at", F.current_timestamp()))
print(f"claims: {clean_claims.count():,} clean, {quarantine.count():,} quarantined")

merge_into(clean_claims, "claims", "claim_id")
# Quarantine appends per run (full audit trail); dedupe on claim_id+run_id if re-run
quarantine.write.format("delta").mode("append").saveAsTable(f"{SILVER}.quarantine_claims")

# ---------------------------------------------------------------- payments DQ checks
payments = latest_bronze("payments").dropDuplicates(["payment_id"])
valid_claims = clean_claims.select(F.col("claim_id").alias("_cid"))
payments = payments.join(valid_claims, payments.claim_id == valid_claims._cid, "left")
pay_reason = F.concat_ws("; ",
    F.when(F.col("paid_amount").isNull() | (F.col("paid_amount") <= 0), "INVALID_PAID_AMOUNT"),
    F.when(F.col("payment_date").isNull() | (F.col("payment_date") > TODAY), "FUTURE_OR_NULL_PAYMENT_DATE"),
    F.when(F.col("_cid").isNull(), "ORPHAN_OR_QUARANTINED_CLAIM_FK"),
)
payments = payments.withColumn("failure_reason", pay_reason)
clean_payments = payments.filter(F.col("failure_reason") == "").drop("_cid", "failure_reason")
bad_payments = (payments.filter(F.col("failure_reason") != "").drop("_cid")
                .withColumn("run_id", F.lit(run_id))
                .withColumn("quarantined_at", F.current_timestamp()))
print(f"payments: {clean_payments.count():,} clean, {bad_payments.count():,} quarantined")
merge_into(clean_payments, "payments", "payment_id")
bad_payments.write.format("delta").mode("append").saveAsTable(f"{SILVER}.quarantine_payments")
