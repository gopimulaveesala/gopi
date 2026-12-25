-- mysql_source_setup.sql
-- Optional OLTP source simulating the hospital's operational system.
-- Fabric reaches this via a Data Pipeline Copy activity + On-Premises Data Gateway
-- (or skip MySQL entirely and drop the generated CSVs into Lakehouse Files/raw/).
--
-- NOTE: deliberately NO foreign-key constraints and nullable insurance_id --
-- the source is messy by design; the Silver layer enforces quality, not the OLTP.

CREATE DATABASE IF NOT EXISTS hospital_oltp;
USE hospital_oltp;

CREATE TABLE IF NOT EXISTS patients (
    patient_id    VARCHAR(20)  NOT NULL,
    first_name    VARCHAR(50),
    last_name     VARCHAR(50),
    date_of_birth DATE,
    gender        CHAR(1),
    city          VARCHAR(50),
    insurance_id  VARCHAR(20),
    payer_name    VARCHAR(100),
    PRIMARY KEY (patient_id)
);

CREATE TABLE IF NOT EXISTS lab_results (
    lab_id         VARCHAR(20) NOT NULL,
    patient_id     VARCHAR(20),
    test_name      VARCHAR(100),
    department_raw VARCHAR(100),
    test_date      DATE,
    result_value   DECIMAL(12,2),
    unit           VARCHAR(20),
    status         VARCHAR(20),
    PRIMARY KEY (lab_id),
    INDEX idx_lab_patient (patient_id)
);

CREATE TABLE IF NOT EXISTS claims (
    claim_id       VARCHAR(20) NOT NULL,   -- not unique in practice: duplicates exist,
    patient_id     VARCHAR(20),            -- so no PK here; Silver deduplicates.
    lab_id         VARCHAR(20),
    department_raw VARCHAR(100),
    service_date   DATE,
    claim_date     DATE,
    claimed_amount DECIMAL(14,2),
    insurance_id   VARCHAR(20) NULL,
    claim_status   VARCHAR(30),
    diagnosis_code VARCHAR(20),
    procedure_code VARCHAR(20),
    INDEX idx_claim_id (claim_id),
    INDEX idx_claim_patient (patient_id),
    INDEX idx_claim_date (claim_date)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id     VARCHAR(20) NOT NULL,
    claim_id       VARCHAR(20),
    payment_date   DATE,
    paid_amount    DECIMAL(14,2),
    payment_method VARCHAR(30),
    payer_name     VARCHAR(100),
    PRIMARY KEY (payment_id),
    INDEX idx_payment_claim (claim_id)
);
