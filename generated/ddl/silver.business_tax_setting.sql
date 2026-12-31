-- GENERATED from contracts/silver.business_tax_setting.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:business_tax_setting
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.business_tax_setting (
  alias text not null primary key,
  vat_since date,
  tax_parts numeric(4,2) not null,
  other_income numeric(14,2) not null
);

COMMENT ON TABLE silver.business_tax_setting IS 'Reference table, replaced on every run.';
COMMENT ON COLUMN silver.business_tax_setting.alias IS 'Business alias.';
COMMENT ON COLUMN silver.business_tax_setting.vat_since IS 'Forced start of VAT liability; empty: derived from the declarations.';
COMMENT ON COLUMN silver.business_tax_setting.tax_parts IS 'Household tax parts.';
COMMENT ON COLUMN silver.business_tax_setting.other_income IS 'Other yearly taxable income of the household. [classification: confidential]';
