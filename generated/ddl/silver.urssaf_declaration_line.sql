-- GENERATED from contracts/silver.urssaf_declaration_line.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:urssaf_declaration_line
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.urssaf_declaration_line (
  entity text not null,
  period date not null,
  activity text not null,
  turnover numeric(12,2) not null,
  contributions numeric(12,2),
  cfp numeric(12,2),
  vl_tax numeric(12,2),
  contributions_rate numeric(6,3),
  cfp_rate numeric(6,3),
  vl_rate numeric(6,3),
  CONSTRAINT pk_urssaf_declaration_line PRIMARY KEY (entity, period, activity)
);

COMMENT ON TABLE silver.urssaf_declaration_line IS 'Lines of each declaration.';
COMMENT ON COLUMN silver.urssaf_declaration_line.entity IS 'Business alias.';
COMMENT ON COLUMN silver.urssaf_declaration_line.period IS 'Declared month.';
COMMENT ON COLUMN silver.urssaf_declaration_line.activity IS 'bnc | bic_sales | bic_services | lmtc.';
COMMENT ON COLUMN silver.urssaf_declaration_line.turnover IS 'Turnover. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration_line.contributions IS 'Social contributions. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration_line.cfp IS 'Training contribution. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration_line.vl_tax IS 'Versement libératoire. [classification: confidential]';
COMMENT ON COLUMN silver.urssaf_declaration_line.contributions_rate IS 'Percent.';
COMMENT ON COLUMN silver.urssaf_declaration_line.cfp_rate IS 'Percent.';
COMMENT ON COLUMN silver.urssaf_declaration_line.vl_rate IS 'Percent.';
