{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key=['entity', 'period'], on_schema_change='fail', full_refresh=false) }}

{# One row per business and declared month (the month printed on the document: file names are not reliable). #}
with latest as (
  select distinct on (entity, data->>'period') *
  from {{ source('bronze', 'business_document') }}
  where status = 'parsed' and kind = 'urssaf'
  order by entity, data->>'period', _ingested_at desc
)
select
  entity,
  (data->>'period')::date                   as period,
  (data->>'turnover')::numeric(12,2)        as turnover,
  (data->>'contributions')::numeric(12,2)   as contributions,
  (data->>'cfp')::numeric(12,2)             as cfp,
  (data->>'vl_tax')::numeric(12,2)          as vl_tax,
  (data->>'total_due')::numeric(12,2)       as total_due,
  (data->>'paid_amount')::numeric(12,2)     as paid_amount,
  (data->>'payment_date')::date             as payment_date,
  data->>'payment_mode'                     as payment_mode,
  data->>'channel'                          as channel,
  (data->>'declared_on')::date              as declared_on,
  (data->>'due_date')::date                 as due_date,
  layout,
  sha256                                    as source_sha256
from latest
