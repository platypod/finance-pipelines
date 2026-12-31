-- GENERATED from contracts/gold.business_split.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:gold:business_split
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS gold.business_split (
  entity text not null,
  month date not null,
  vat_mode text not null,
  part text not null,
  person text not null,
  owner text not null,
  amount numeric(14,2) not null,
  CONSTRAINT pk_business_split PRIMARY KEY (entity, month, vat_mode, part)
);

COMMENT ON TABLE gold.business_split IS 'One row per business, month of work, VAT assumption and part: a snapshot, recomputed on every run.';
COMMENT ON COLUMN gold.business_split.entity IS 'Business alias.';
COMMENT ON COLUMN gold.business_split.month IS 'Month of work (first day).';
COMMENT ON COLUMN gold.business_split.vat_mode IS 'included: VAT comes out of the invoiced amount; on_top: the client pays it in addition.';
COMMENT ON COLUMN gold.business_split.part IS 'urssaf_paid, urssaf_due, vat_due, income_tax_paid, income_tax_due, kept or received.';
COMMENT ON COLUMN gold.business_split.person IS 'Whose figures.';
COMMENT ON COLUMN gold.business_split.owner IS 'Visibility principal.';
COMMENT ON COLUMN gold.business_split.amount IS 'Euros; income_tax_due is negative when more was paid than is due. [classification: confidential]';
