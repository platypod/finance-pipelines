-- GENERATED from contracts/gold.business_pending.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:gold:business_pending
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS gold.business_pending (
  entity text not null primary key,
  person text not null,
  owner text not null,
  pending_invoices integer not null,
  pending_turnover numeric(14,2),
  charge_rate numeric(6,3),
  set_aside numeric(14,2),
  next_period date,
  next_payment numeric(14,2)
);

COMMENT ON TABLE gold.business_pending IS 'One row per business: a snapshot, recomputed on every run.';
COMMENT ON COLUMN gold.business_pending.entity IS 'Business alias.';
COMMENT ON COLUMN gold.business_pending.person IS 'Whose figures.';
COMMENT ON COLUMN gold.business_pending.owner IS 'Visibility principal.';
COMMENT ON COLUMN gold.business_pending.pending_invoices IS 'Invoices not yet declared.';
COMMENT ON COLUMN gold.business_pending.pending_turnover IS 'Their total. [classification: confidential]';
COMMENT ON COLUMN gold.business_pending.charge_rate IS 'Latest declared rates: contributions + CFP + versement libératoire, percent.';
COMMENT ON COLUMN gold.business_pending.set_aside IS 'Cash to keep for all pending invoices. [classification: confidential]';
COMMENT ON COLUMN gold.business_pending.next_period IS 'Month the next of them is expected to be declared.';
COMMENT ON COLUMN gold.business_pending.next_payment IS 'Expected payment for that month. [classification: confidential]';
