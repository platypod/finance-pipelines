{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key=['entity', 'invoice_number'], on_schema_change='fail', full_refresh=false) }}

{# One row per business and invoice number: the latest successfully parsed file wins (a re-issued invoice replaces the old one). #}
with latest as (
  select distinct on (entity, data->>'invoice_number') *
  from {{ source('bronze', 'business_document') }}
  where status = 'parsed' and kind = 'invoice'
  order by entity, data->>'invoice_number', _ingested_at desc
)
select
  entity,
  data->>'invoice_number'                        as invoice_number,
  substr(data->>'invoice_number', 5)::integer    as sequence,
  (data->>'issue_date')::date                    as issue_date,
  (data->>'service_start')::date                 as service_start,
  (data->>'service_end')::date                   as service_end,
  (data->>'days')::numeric(6,2)                  as days,
  (data->>'amount_ht')::numeric(12,2)            as amount_ht,
  (data->>'vat_rate')::numeric(5,2)              as vat_rate,
  (data->>'amount_total')::numeric(12,2)         as amount_total,
  data->>'client_name'                           as client_name,
  data->>'client_order_ref'                      as client_order_ref,
  layout,
  sha256                                         as source_sha256
from latest
