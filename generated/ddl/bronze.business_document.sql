-- GENERATED from contracts/bronze.business_document.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:bronze:business_document
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS bronze.business_document (
  entity text not null,
  sha256 text not null,
  kind text not null,
  source_path text not null,
  size_bytes bigint not null,
  file_mtime timestamptz not null,
  layout text not null,
  parser_version text not null,
  status text not null,
  warnings jsonb not null,
  data jsonb not null,
  _run_id uuid not null,
  _ingested_at timestamptz not null,
  CONSTRAINT pk_business_document PRIMARY KEY (entity, sha256)
);

COMMENT ON TABLE bronze.business_document IS 'One row per business and distinct file content.';
COMMENT ON COLUMN bronze.business_document.entity IS 'Business alias (business.yaml).';
COMMENT ON COLUMN bronze.business_document.sha256 IS 'SHA-256 of the file content.';
COMMENT ON COLUMN bronze.business_document.kind IS 'invoice | urssaf | unknown.';
COMMENT ON COLUMN bronze.business_document.source_path IS 'Path relative to the business root.';
COMMENT ON COLUMN bronze.business_document.size_bytes IS 'File size.';
COMMENT ON COLUMN bronze.business_document.file_mtime IS 'File modification time.';
COMMENT ON COLUMN bronze.business_document.layout IS 'Detected layout.';
COMMENT ON COLUMN bronze.business_document.parser_version IS 'Parser that read it.';
COMMENT ON COLUMN bronze.business_document.status IS 'parsed | review | unsupported.';
COMMENT ON COLUMN bronze.business_document.warnings IS 'Failed self-checks.';
COMMENT ON COLUMN bronze.business_document.data IS 'Parsed figures. [classification: confidential]';
COMMENT ON COLUMN bronze.business_document._run_id IS 'Pipeline run that loaded the row.';
COMMENT ON COLUMN bronze.business_document._ingested_at IS 'Load time.';
