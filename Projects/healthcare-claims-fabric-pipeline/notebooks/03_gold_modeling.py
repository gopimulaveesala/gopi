"""
03_gold_modeling.py  (Fabric Notebook: nb_03_gold_modeling)
Silver -> Gold star schema in lh_healthcare_gold, served to Power BI via
Direct Lake and queryable through the Lakehouse SQL Analytics Endpoint.

  fact_claims     grain: one row per claim, payments pre-aggregated
  dim_patient     SCD Type 2 (effective_from / effective_to / is_current)
  dim_department  canonical departments
  dim_date        calendar 2025-2027
  quarantine_claims (copy)  so the DQ monitor page can use Direct Lake too
"""
from datetime import date

from delta.tables import DeltaTable
from pyspark.sql import functions as F

SILVER, GOLD = "lh_healthcare_silver.dbo", "lh_healthcare_gold.dbo"  # schema-enabled Lakehouses need .dbo
TODAY = date.today().isoformat()

claims = spark.table(f"{SILVER}.claims")
payments = spark.table(f"{SILVER}.payments")
patients = spark.table(f"{SILVER}.patients")

# ---------------------------------------------------------------- dim_department
dim_department = (claims.select("department").distinct()
                  .withColumn("department_key", F.abs(F.hash("department")))
                  .select("department_key", F.col("department").alias("department_name")))
dim_department.write.format("delta").mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{GOLD}.dim_department")

# ---------------------------------------------------------------- dim_date
dim_date = (spark.range(0, 365 * 3).select(F.expr("date_add('2025-01-01', CAST(id AS INT))").alias("date"))
            .withColumn("date_key", F.date_format("date", "yyyyMMdd").cast("int"))
            .withColumn("year", F.year("date")).withColumn("month", F.month("date"))
            .withColumn("month_name", F.date_format("date", "MMMM"))
            .withColumn("year_month", F.date_format("date", "yyyy-MM"))
            .withColumn("quarter", F.quarter("date"))
            .withColumn("day_name", F.date_format("date", "EEEE"))
            .withColumn("is_weekend", F.dayofweek("date").isin(1, 7)))
dim_date.write.format("delta").mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{GOLD}.dim_date")

# ---------------------------------------------------------------- dim_patient (SCD2)
# Tracked attributes: city, payer_name, insurance_id. A change closes the
# current row (effective_to = today, is_current = false) and inserts a new one.
incoming = (patients.select("patient_id", "first_name", "last_name", "date_of_birth",
                            "gender", "city", "insurance_id", "payer_name")
            .withColumn("patient_key", F.abs(F.hash(F.col("patient_id"), F.lit(TODAY))))
            .withColumn("effective_from", F.lit(TODAY).cast("date"))
            .withColumn("effective_to", F.lit(None).cast("date"))
            .withColumn("is_current", F.lit(True)))

target = f"{GOLD}.dim_patient"
if not spark.catalog.tableExists(target):
    incoming.write.format("delta").saveAsTable(target)
else:
    dim = DeltaTable.forName(spark, target)
    changed = (incoming.alias("s").join(
        spark.table(target).filter("is_current").alias("t"), "patient_id")
        .filter((F.col("s.city") != F.col("t.city"))
                | (F.col("s.payer_name") != F.col("t.payer_name"))
                | (F.col("s.insurance_id") != F.col("t.insurance_id")))
        .select("s.*"))
    # 1) close superseded current rows
    (dim.alias("t").merge(changed.alias("s"),
                          "t.patient_id = s.patient_id AND t.is_current = true")
     .whenMatchedUpdate(set={"effective_to": F.lit(TODAY).cast("date"), "is_current": F.lit(False)})
     .execute())
    # 2) insert new versions + brand-new patients
    new_patients = incoming.join(spark.table(target).select("patient_id").distinct(),
                                 "patient_id", "left_anti")
    changed.unionByName(new_patients).write.format("delta").mode("append").saveAsTable(target)
print(f"gold.dim_patient: {spark.table(target).count():,} rows "
      f"({spark.table(target).filter('is_current').count():,} current)")

# ---------------------------------------------------------------- fact_claims
pay_agg = payments.groupBy("claim_id").agg(
    F.sum("paid_amount").alias("paid_amount"),
    F.min("payment_date").alias("first_payment_date"),
    F.max("payment_date").alias("last_payment_date"),
    F.count("*").alias("payment_count"),
)
current_patients = spark.table(target).filter("is_current").select("patient_id", "patient_key")

fact = (claims.join(pay_agg, "claim_id", "left")
        .join(current_patients, "patient_id", "left")
        .join(dim_department, claims.department == dim_department.department_name, "left")
        .withColumn("paid_amount", F.coalesce("paid_amount", F.lit(0.0)))
        .withColumn("revenue_leakage", F.col("claimed_amount") - F.col("paid_amount"))
        .withColumn("settlement_days",
                    F.datediff("last_payment_date", "claim_date"))
        .withColumn("service_date_key", F.date_format("service_date", "yyyyMMdd").cast("int"))
        .withColumn("claim_date_key", F.date_format("claim_date", "yyyyMMdd").cast("int"))
        .select("claim_id", "patient_key", "department_key", "service_date_key", "claim_date_key",
                "claim_status", "diagnosis_code", "procedure_code",
                "claimed_amount", "paid_amount", "revenue_leakage",
                "payment_count", "settlement_days", "first_payment_date", "last_payment_date"))
# Full rebuild each run: Gold is derived, Silver is the system of record.
fact.write.format("delta").mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{GOLD}.fact_claims")
print(f"gold.fact_claims: {fact.count():,} rows")

# Quarantine copy for the DQ monitor (Direct Lake reads one Lakehouse)
spark.table(f"{SILVER}.quarantine_claims").write.format("delta").mode("overwrite") \
    .option("overwriteSchema", "true").saveAsTable(f"{GOLD}.quarantine_claims")
