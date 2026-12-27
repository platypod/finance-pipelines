-- GENERATED from contracts/silver.invoice_declaration_match.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:invoice_declaration_match
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.invoice_declaration_match (
  entity text not null,
  invoice_number text not null,
  declaration_period date not null,
  lag_months integer not null,
  CONSTRAINT pk_invoice_declaration_match PRIMARY KEY (entity, invoice_number)
);

COMMENT ON TABLE silver.invoice_declaration_match IS 'One row per matched invoice; unmatched invoices are still waiting to be declared.';
COMMENT ON COLUMN silver.invoice_declaration_match.entity IS 'Business alias.';
COMMENT ON COLUMN silver.invoice_declaration_match.invoice_number IS 'Invoice.';
COMMENT ON COLUMN silver.invoice_declaration_match.declaration_period IS 'Declared month.';
COMMENT ON COLUMN silver.invoice_declaration_match.lag_months IS 'Months from the invoice date to the declared month.';
