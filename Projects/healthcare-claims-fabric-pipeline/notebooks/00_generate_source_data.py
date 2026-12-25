"""
00_generate_source_data.py
Synthetic healthcare claims data generator (portfolio project).

Runs in three places with zero extra dependencies (Python stdlib only):
  1. Locally (Windows/macOS/Linux):  python 00_generate_source_data.py --out ../data/raw
  2. Microsoft Fabric Notebook: paste into a cell, set OUT_DIR to a Lakehouse
     Files path, e.g. "/lakehouse/default/Files/raw", then run main().
  3. Seed MySQL (optional OLTP source): add --mysql with MYSQL_* env vars set
     (requires `pip install mysql-connector-python`).

Generates 4 tables: patients, lab_results, claims (5,000+), payments.
Injects ~10-15% messy rows so the Silver layer has real work to do:
  duplicate claim_ids, null insurance_ids, negative payments, future
  service/test dates, orphaned foreign keys, inconsistent department names.
"""
from __future__ import annotations

import argparse
import csv
import os
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
N_PATIENTS = 1_200
N_CLAIMS = 5_200
START = date(2025, 1, 1)
END = date(2026, 6, 30)          # "today" for the demo; dates after this = future-date defects
FUTURE = date(2027, 12, 31)

# Canonical department -> messy variants seen in source systems
DEPARTMENTS = {
    "Cardiology": ["Cardiology", "CARDIOLOGY", "Cardio", "cardiology "],
    "Radiology": ["Radiology", "RADIOLOGY", "Radiology Dept", "X-Ray"],
    "Pathology": ["Pathology", "PATHOLOGY", "Lab - Pathology", "pathology"],
    "Emergency": ["Emergency", "ER", "EMERGENCY", "Emergency Dept"],
    "Orthopedics": ["Orthopedics", "ORTHO", "Orthopaedics", "orthopedics"],
    "Neurology": ["Neurology", "NEURO", "Neurology Dept", "neurology"],
}
PAYERS = ["StarHealth", "CarePlus Insurance", "MediShield", "Apollo Munich", "Self-Pay"]
TESTS = ["CBC", "HbA1c", "Lipid Profile", "MRI Brain", "CT Abdomen", "ECG", "X-Ray Chest", "LFT"]
FIRST = ["Aarav", "Priya", "Rahul", "Sneha", "Vikram", "Ananya", "Kiran", "Divya", "Arjun", "Meera"]
LAST = ["Sharma", "Reddy", "Patel", "Nair", "Khan", "Iyer", "Gupta", "Rao", "Singh", "Das"]


def rand_date(rng: random.Random, lo: date = START, hi: date = END) -> date:
    return lo + timedelta(days=rng.randint(0, (hi - lo).days))


def dept_variant(rng: random.Random) -> tuple[str, str]:
    """Return (canonical, as-received) department; ~35% of rows use a messy variant."""
    canonical = rng.choice(list(DEPARTMENTS))
    variants = DEPARTMENTS[canonical]
    received = canonical if rng.random() < 0.65 else rng.choice(variants)
    return canonical, received


def generate(seed: int = SEED) -> dict[str, list[dict]]:
    rng = random.Random(seed)
    patients, labs, claims, payments = [], [], [], []

    for i in range(1, N_PATIENTS + 1):
        patients.append({
            "patient_id": f"P{i:05d}",
            "first_name": rng.choice(FIRST),
            "last_name": rng.choice(LAST),
            "date_of_birth": rand_date(rng, date(1945, 1, 1), date(2015, 12, 31)).isoformat(),
            "gender": rng.choice(["M", "F"]),
            "city": rng.choice(["Hyderabad", "Vijayawada", "Bengaluru", "Chennai", "Pune"]),
            "insurance_id": f"INS{rng.randint(100000, 999999)}",
            "payer_name": rng.choice(PAYERS),
        })
    patient_ids = [p["patient_id"] for p in patients]
    insurance_of = {p["patient_id"]: p["insurance_id"] for p in patients}

    for i in range(1, N_CLAIMS + 1):
        claim_id = f"C{i:06d}"
        patient_id = rng.choice(patient_ids)
        canonical_dept, received_dept = dept_variant(rng)
        service_date = rand_date(rng)
        claimed = round(rng.uniform(500, 150_000), 2)
        status = rng.choices(["Approved", "Rejected", "Pending", "Partially Paid"],
                             weights=[55, 15, 15, 15])[0]

        # --- lab result linked to this claim ---
        lab_id = f"L{i:06d}"
        labs.append({
            "lab_id": lab_id,
            "patient_id": patient_id,
            "test_name": rng.choice(TESTS),
            "department_raw": received_dept,
            "test_date": service_date.isoformat(),
            "result_value": round(rng.uniform(0.5, 250), 2),
            "unit": rng.choice(["mg/dL", "g/dL", "mmol/L", "IU/L"]),
            "status": rng.choice(["Final", "Final", "Final", "Preliminary"]),
        })

        claim = {
            "claim_id": claim_id,
            "patient_id": patient_id,
            "lab_id": lab_id,
            "department_raw": received_dept,
            "service_date": service_date.isoformat(),
            "claim_date": (service_date + timedelta(days=rng.randint(0, 14))).isoformat(),
            "claimed_amount": claimed,
            "insurance_id": insurance_of[patient_id],
            "claim_status": status,
            "diagnosis_code": f"ICD-{rng.randint(100, 999)}",
            "procedure_code": f"CPT-{rng.randint(10000, 99999)}",
        }

        # --- inject defects (each ~2-4% of claims; ~12% of rows affected overall) ---
        roll = rng.random()
        if roll < 0.03:
            claim["insurance_id"] = ""                       # null insurance_id
        elif roll < 0.06:
            claim["service_date"] = rand_date(rng, END + timedelta(days=1), FUTURE).isoformat()
        elif roll < 0.09:
            claim["patient_id"] = f"P{rng.randint(90000, 99999)}"   # orphan FK
        elif roll < 0.11:
            claim["claimed_amount"] = -abs(claimed)          # negative claimed amount
        claims.append(claim)

        # duplicate claim_id: exact copy re-sent by source (~3%)
        if rng.random() < 0.03:
            claims.append(dict(claim))

        # --- payment (none for Pending/Rejected most of the time) ---
        if status in ("Approved", "Partially Paid") or rng.random() < 0.05:
            paid_ratio = rng.uniform(0.85, 1.0) if status == "Approved" else rng.uniform(0.3, 0.8)
            paid = round(claimed * paid_ratio, 2)
            if rng.random() < 0.03:
                paid = -abs(paid)                            # negative payment defect
            payments.append({
                "payment_id": f"PAY{len(payments) + 1:06d}",
                "claim_id": claim_id if rng.random() > 0.02 else f"C{rng.randint(900000, 999999)}",
                "payment_date": (service_date + timedelta(days=rng.randint(7, 90))).isoformat(),
                "paid_amount": paid,
                "payment_method": rng.choice(["NEFT", "UPI", "Card", "Cheque"]),
                "payer_name": rng.choice(PAYERS),
            })

    # future-dated lab tests (~2%)
    for lab in labs:
        if rng.random() < 0.02:
            lab["test_date"] = rand_date(rng, END + timedelta(days=1), FUTURE).isoformat()

    return {"patients": patients, "lab_results": labs, "claims": claims, "payments": payments}


def write_csvs(tables: dict[str, list[dict]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        path = out_dir / f"{name}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"{name}: {len(rows):,} rows -> {path}")


def seed_mysql(tables: dict[str, list[dict]]) -> None:
    """Optional: load into MySQL using sql/mysql_source_setup.sql DDL first."""
    import mysql.connector  # pip install mysql-connector-python

    conn = mysql.connector.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"),
        user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DB", "hospital_oltp"),
    )
    cur = conn.cursor()
    for name, rows in tables.items():
        cols = list(rows[0].keys())
        sql = f"INSERT INTO {name} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
        cur.executemany(sql, [[r[c] if r[c] != "" else None for c in cols] for r in rows])
        print(f"MySQL {name}: {len(rows):,} rows")
    conn.commit()
    cur.close()
    conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="../data/raw", help="CSV output folder")
    parser.add_argument("--mysql", action="store_true", help="also seed MySQL (env vars required)")
    args = parser.parse_args()

    tables = generate()
    write_csvs(tables, Path(args.out))
    if args.mysql:
        seed_mysql(tables)


if __name__ == "__main__":
    main()
