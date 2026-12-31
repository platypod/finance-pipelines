-- GENERATED from contracts/gold.loan.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:gold:loan
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS gold.loan (
  loan text not null primary key,
  label text not null,
  person text not null,
  owner text not null,
  principal numeric(14,2) not null,
  annual_rate numeric(7,4) not null,
  months integer not null,
  instalment numeric(12,2) not null,
  insurance numeric(12,2) not null,
  upfront_fees numeric(12,2) not null,
  first_due date not null,
  first_extra_interest numeric(12,2) not null,
  fee_rule text not null,
  min_early_repayment_pct numeric(6,2) not null,
  early_repayments jsonb not null
);

COMMENT ON TABLE gold.loan IS 'One row per loan of loans.yaml.';
COMMENT ON COLUMN gold.loan.loan IS 'Loan alias.';
COMMENT ON COLUMN gold.loan.label IS 'Name shown in the dashboard.';
COMMENT ON COLUMN gold.loan.person IS 'Whose loan: a login, or joint.';
COMMENT ON COLUMN gold.loan.owner IS 'Who may see it: a login or group:<name>.';
COMMENT ON COLUMN gold.loan.principal IS 'Amount borrowed. [classification: confidential]';
COMMENT ON COLUMN gold.loan.annual_rate IS 'Fixed yearly rate, percent, without insurance.';
COMMENT ON COLUMN gold.loan.months IS 'Number of monthly instalments.';
COMMENT ON COLUMN gold.loan.instalment IS 'Monthly instalment without insurance. [classification: confidential]';
COMMENT ON COLUMN gold.loan.insurance IS 'Monthly loan insurance, all insured people together. [classification: confidential]';
COMMENT ON COLUMN gold.loan.upfront_fees IS 'Fees paid once at the start (file, guarantee). [classification: confidential]';
COMMENT ON COLUMN gold.loan.first_due IS 'Date of the first instalment.';
COMMENT ON COLUMN gold.loan.first_extra_interest IS 'Interest added to the first instalment for a late start (intérêts intercalaires). [classification: confidential]';
COMMENT ON COLUMN gold.loan.fee_rule IS 'Early-repayment fee: mortgage | consumer | none (see migrations/002_loans.sql).';
COMMENT ON COLUMN gold.loan.min_early_repayment_pct IS 'Smallest early repayment the contract allows, percent of the principal.';
COMMENT ON COLUMN gold.loan.early_repayments IS 'Early repayments already made: [{date, amount, effect}].';
