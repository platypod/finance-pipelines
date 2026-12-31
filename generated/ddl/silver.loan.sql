-- GENERATED from contracts/silver.loan.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:loan
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.loan (
  loan text not null primary key,
  label text not null,
  person text not null,
  visibility text not null,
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
  early_repayments jsonb not null,
  statement_account text,
  statement_label text
);

COMMENT ON TABLE silver.loan IS 'Reference table, replaced on every run.';
COMMENT ON COLUMN silver.loan.loan IS 'Loan alias.';
COMMENT ON COLUMN silver.loan.label IS 'Name shown in the dashboard.';
COMMENT ON COLUMN silver.loan.person IS 'Whose loan: a login, or joint.';
COMMENT ON COLUMN silver.loan.visibility IS 'Who may see it: a login or group:<name>.';
COMMENT ON COLUMN silver.loan.principal IS 'Amount borrowed. [classification: confidential]';
COMMENT ON COLUMN silver.loan.annual_rate IS 'Fixed yearly rate, percent, without insurance.';
COMMENT ON COLUMN silver.loan.months IS 'Number of monthly instalments.';
COMMENT ON COLUMN silver.loan.instalment IS 'Monthly instalment without insurance. [classification: confidential]';
COMMENT ON COLUMN silver.loan.insurance IS 'Monthly loan insurance, all insured people together. [classification: confidential]';
COMMENT ON COLUMN silver.loan.upfront_fees IS 'Fees paid once at the start (file, guarantee). [classification: confidential]';
COMMENT ON COLUMN silver.loan.first_due IS 'Date of the first instalment.';
COMMENT ON COLUMN silver.loan.first_extra_interest IS 'Interest added to the first instalment for a late start (intérêts intercalaires). [classification: confidential]';
COMMENT ON COLUMN silver.loan.fee_rule IS 'Early-repayment fee: mortgage | consumer | none (see migrations/002_loans.sql).';
COMMENT ON COLUMN silver.loan.min_early_repayment_pct IS 'Smallest early repayment the contract allows, percent of the principal.';
COMMENT ON COLUMN silver.loan.early_repayments IS 'Early repayments already made: [{date, amount, effect}].';
COMMENT ON COLUMN silver.loan.statement_account IS 'Account alias the instalments leave from; empty = any.';
COMMENT ON COLUMN silver.loan.statement_label IS 'PostgreSQL regex on the operation label; empty = not checked against the statements.';
