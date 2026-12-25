"""
01_bronze_ingestion.py  (Fabric Notebook: nb_01_bronze_ingestion)
Raw CSVs in Lakehouse Files/raw/  ->  Bronze Delta tables, as-received.

Bronze rules: no cleaning, no filtering, no type "fixes" beyond parsing.
Every row gets lineage metadata: _run_id, _ingested_at, _source_system.
Attach lh_healthcare_bronze as the default Lakehouse before running.

Pipeline parameters (set as notebook parameters in pl_healthcare_claims_daily):
  run_id        - unique id for this pipeline run (e.g. @pipeline().RunId)
  source_system - "csv_drop" or "mysql_oltp"
  load_date     - yyyy-MM-dd folder under Files/raw/ (defaults to today)
"""
from datetime import datetime, timezone

from pyspark.sql import functions as F
from pyspark.sql.types import DateType, DoubleType, StringType, StructField, StructType

# --- parameters (overridden by the Data Pipeline) ---
run_id = "manual-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
source_system = "csv_drop"
load_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

RAW_BASE = "Files/raw"          # in lh_healthcare_bronze
BRONZE = "lh_healthcare_bronze.dbo"  # schema-enabled Lakehouse: .dbo prefix required

SCHEMAS = {
    "patients": StructType([
        StructField("patient_id", StringType()), StructField("first_name", StringType()),
        StructField("last_name", StringType()), StructField("date_of_birth", DateType()),
        StructField("gender", StringType()), StructField("city", StringType()),
        StructField("insurance_id", StringType()), StructField("payer_name", StringType()),
    ]),
    "lab_results": StructType([
        StructField("lab_id", StringType()), StructField("patient_id", StringType()),
        StructField("test_name", StringType()), StructField("department_raw", StringType()),
        StructField("test_date", DateType()), StructField("result_value", DoubleType()),
        StructField("unit", StringType()), StructField("status", StringType()),
    ]),
    "claims": StructType([
        StructField("claim_id", StringType()), StructField("patient_id", StringType()),
        StructField("lab_id", StringType()), StructField("department_raw", StringType()),
        StructField("service_date", DateType()), StructField("claim_date", DateType()),
        StructField("claimed_amount", DoubleType()), StructField("insurance_id", StringType()),
        StructField("claim_status", StringType()), StructField("diagnosis_code", StringType()),
        StructField("procedure_code", StringType()),
    ]),
    "payments": StructType([
        StructField("payment_id", StringType()), StructField("claim_id", StringType()),
        StructField("payment_date", DateType()), StructField("paid_amount", DoubleType()),
        StructField("payment_method", StringType()), StructField("payer_name", StringType()),
    ]),
}


def ingest(table: str) -> int:
    """Read one raw CSV, stamp lineage columns, append to the Bronze Delta table.

    Append (not overwrite) keeps an auditable history of every load; Silver
    deduplicates on business keys, so re-running a load never double-counts
    downstream. For a full-snapshot source, switch mode to "overwrite" with
    option("overwriteSchema", "true").
    """
    path = f"{RAW_BASE}/{load_date}/{table}.csv"
    df = (spark.read.option("header", True).schema(SCHEMAS[table]).csv(path)
          .withColumn("_run_id", F.lit(run_id))
          .withColumn("_ingested_at", F.current_timestamp())
          .withColumn("_source_system", F.lit(source_system)))
    count = df.count()
    df.write.format("delta").mode("append").saveAsTable(f"{BRONZE}.{table}")
    print(f"bronze.{table}: {count:,} rows appended (run_id={run_id})")
    return count


for table_name in SCHEMAS:
    ingest(table_name)

# MySQL variant: replace the CSV read with a pipeline Copy activity
# (MySQL source via On-Premises Data Gateway -> Lakehouse Files/raw/<date>/),
# or read JDBC directly here:
#   df = spark.read.format("jdbc").options(
#       url="jdbc:mysql://<host>:3306/hospital_oltp", dbtable=table,
#       user=..., password=notebookutils.credentials.getSecret(...)).load()
# Never hard-code credentials; use Key Vault via notebookutils.
