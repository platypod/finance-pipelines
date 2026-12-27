-- GENERATED from contracts/gold.business_measure.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:gold:business_measure
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS gold.business_measure (
  period date not null,
  measure text not null,
  person text not null,
  owner text not null,
  value numeric(14,2),
  ytd_value numeric(14,2),
  r12_value numeric(14,2),
  CONSTRAINT pk_business_measure PRIMARY KEY (period, measure, person, owner)
);

COMMENT ON TABLE gold.business_measure IS 'One row per month, measure, person and owner. Only months with data: an absent month is unknown, not zero.';
COMMENT ON COLUMN gold.business_measure.period IS 'Month: of service for invoiced figures, of declaration for URSSAF figures.';
COMMENT ON COLUMN gold.business_measure.measure IS 'invoiced_ht | days_worked | daily_rate | turnover_declared | urssaf_contributions | urssaf_cfp | income_tax_vl | urssaf_total | net_after_charges | effective_charge_rate | payment_lag.';
COMMENT ON COLUMN gold.business_measure.person IS 'Whose figures.';
COMMENT ON COLUMN gold.business_measure.owner IS 'Visibility principal (metrics owner label).';
COMMENT ON COLUMN gold.business_measure.value IS 'For the month. [classification: confidential]';
COMMENT ON COLUMN gold.business_measure.ytd_value IS 'Calendar year to date; NULL for ratios. [classification: confidential]';
COMMENT ON COLUMN gold.business_measure.r12_value IS 'Rolling 12 months; NULL for ratios and until 12 months of history. [classification: confidential]';
