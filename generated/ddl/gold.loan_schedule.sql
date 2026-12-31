-- GENERATED from contracts/gold.loan_schedule.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:gold:loan_schedule
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS gold.loan_schedule (
  loan text not null,
  n integer not null,
  label text not null,
  person text not null,
  owner text not null,
  due_date date not null,
  opening numeric(14,2) not null,
  interest numeric(12,2) not null,
  principal numeric(12,2) not null,
  instalment numeric(12,2) not null,
  insurance numeric(12,2) not null,
  extra numeric(14,2) not null,
  fee numeric(12,2) not null,
  closing numeric(14,2) not null,
  statement_status text not null,
  statement_date date,
  statement_amount numeric(12,2),
  CONSTRAINT pk_loan_schedule PRIMARY KEY (loan, n)
);

COMMENT ON TABLE gold.loan_schedule IS 'One row per loan and instalment. Dates run into the future: the dashboard splits paid and to come on today''s date.';
COMMENT ON COLUMN gold.loan_schedule.loan IS 'Loan alias.';
COMMENT ON COLUMN gold.loan_schedule.n IS 'Instalment number, from 1.';
COMMENT ON COLUMN gold.loan_schedule.label IS 'Name shown in the dashboard.';
COMMENT ON COLUMN gold.loan_schedule.person IS 'Whose loan.';
COMMENT ON COLUMN gold.loan_schedule.owner IS 'Who may see it.';
COMMENT ON COLUMN gold.loan_schedule.due_date IS 'Date of the instalment.';
COMMENT ON COLUMN gold.loan_schedule.opening IS 'Capital owed before the month''s payments. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.interest IS 'Interest in the instalment. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.principal IS 'Capital in the instalment. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.instalment IS 'Instalment without insurance. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.insurance IS 'Insurance of the month. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.extra IS 'Capital repaid early during the month. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.fee IS 'Early-repayment fee. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.closing IS 'Capital still owed after the month''s payments. [classification: confidential]';
COMMENT ON COLUMN gold.loan_schedule.statement_status IS 'seen | different | missing | not_covered (no statement for that date yet) | not_checked (no statement rule).';
COMMENT ON COLUMN gold.loan_schedule.statement_date IS 'Booking date of the matching operation.';
COMMENT ON COLUMN gold.loan_schedule.statement_amount IS 'Amount of the matching operation. [classification: confidential]';
