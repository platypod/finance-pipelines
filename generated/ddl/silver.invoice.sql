-- GENERATED from contracts/silver.invoice.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:invoice
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.invoice (
  entity text not null,
  invoice_number text not null,
  sequence integer not null,
  issue_date date not null,
  service_start date not null,
  service_end date not null,
  days numeric(6,2) not null,
  amount_ht numeric(12,2) not null,
  vat_rate numeric(5,2) not null,
  amount_total numeric(12,2) not null,
  client_name text,
  client_order_ref text,
  layout text not null,
  source_sha256 text not null,
  CONSTRAINT pk_invoice PRIMARY KEY (entity, invoice_number)
);

COMMENT ON TABLE silver.invoice IS 'Issued invoices.';
COMMENT ON COLUMN silver.invoice.entity IS 'Business alias.';
COMMENT ON COLUMN silver.invoice.invoice_number IS 'Printed number (year + sequence).';
COMMENT ON COLUMN silver.invoice.sequence IS 'Sequence within the year.';
COMMENT ON COLUMN silver.invoice.issue_date IS 'Invoice date.';
COMMENT ON COLUMN silver.invoice.service_start IS 'First day of service.';
COMMENT ON COLUMN silver.invoice.service_end IS 'Last day of service.';
COMMENT ON COLUMN silver.invoice.days IS 'Days billed.';
COMMENT ON COLUMN silver.invoice.amount_ht IS 'Amount excluding VAT. [classification: confidential]';
COMMENT ON COLUMN silver.invoice.vat_rate IS 'VAT rate, percent.';
COMMENT ON COLUMN silver.invoice.amount_total IS 'Total due by the client. [classification: confidential]';
COMMENT ON COLUMN silver.invoice.client_name IS 'Client.';
COMMENT ON COLUMN silver.invoice.client_order_ref IS 'Client order reference.';
COMMENT ON COLUMN silver.invoice.layout IS 'Template.';
COMMENT ON COLUMN silver.invoice.source_sha256 IS 'File.';
