-- GENERATED from contracts/silver.business_entity.odcs.yaml by `pp generate`. Do not edit.

-- Data Contract: urn:platypod:finance:silver:business_entity
-- SQL Dialect: postgres
CREATE TABLE IF NOT EXISTS silver.business_entity (
  alias text not null primary key,
  person text not null,
  visibility text not null
);

COMMENT ON TABLE silver.business_entity IS 'Reference table, replaced on every run.';
COMMENT ON COLUMN silver.business_entity.alias IS 'Business alias.';
COMMENT ON COLUMN silver.business_entity.person IS 'Whose business (login).';
COMMENT ON COLUMN silver.business_entity.visibility IS 'Metrics owner label (login or group:<name>).';
