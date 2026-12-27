-- GENERATED from contracts/silver.urssaf_declaration.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:urssaf_declaration
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.urssaf_declaration (
  entity text not null,
  period date not null,
  turnover numeric(12,2) not null,
  contributions numeric(12,2) not null,
  cfp numeric(12,2) not null,
  vl_tax numeric(12,2) not null,
  total_due numeric(12,2) not null,
  paid_amount numeric(12,2),
  payment_date date,
  payment_mode text,
  channel text,
  declared_on date,
  due_date date,
  layout text not null,
  source_sha256 text not null,
  CONSTRAINT pk_urssaf_declaration PRIMARY KEY (entity, period)
);

COMMENT ON TABLE silver.urssaf_declaration IS 'Monthly URSSAF turnover declarations.';
COMMENT ON COLUMN silver.urssaf_declaration.entity IS 'Business alias.';
COMMENT ON COLUMN silver.urssaf_declaration.period IS 'First day of the declared month.';
COMMENT ON COLUMN silver.urssaf_declaration.turnover IS 'Declared turnover (whole euros). [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration.contributions IS 'Social contributions. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration.cfp IS 'Professional training contribution. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration.vl_tax IS 'Versement libératoire of income tax (0 if not opted). [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration.total_due IS 'Total due. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration.paid_amount IS 'Amount paid. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration.payment_date IS 'Payment date.';
COMMENT ON COLUMN silver.urssaf_declaration.payment_mode IS 'Payment mode.';
COMMENT ON COLUMN silver.urssaf_declaration.channel IS 'Where it was filed (récapitulatif).';
COMMENT ON COLUMN silver.urssaf_declaration.declared_on IS 'Filing date (accusé).';
COMMENT ON COLUMN silver.urssaf_declaration.due_date IS 'Deadline (accusé).';
COMMENT ON COLUMN silver.urssaf_declaration.layout IS 'Template.';
COMMENT ON COLUMN silver.urssaf_declaration.source_sha256 IS 'File.';
