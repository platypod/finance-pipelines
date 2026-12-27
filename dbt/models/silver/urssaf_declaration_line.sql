{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key=['entity', 'period'], on_schema_change='fail', full_refresh=false) }}

select
  d.entity,
  d.period,
  l->>'activity'                                as activity,
  (l->>'turnover')::numeric(12,2)               as turnover,
  (l->>'contributions')::numeric(12,2)          as contributions,
  (l->>'cfp')::numeric(12,2)                    as cfp,
  (l->>'vl_tax')::numeric(12,2)                 as vl_tax,
  (l->>'contributions_rate')::numeric(6,3)      as contributions_rate,
  (l->>'cfp_rate')::numeric(6,3)                as cfp_rate,
  (l->>'vl_rate')::numeric(6,3)                 as vl_rate
from {{ ref('urssaf_declaration') }} d
join {{ source('bronze', 'business_document') }} b on b.entity = d.entity and b.sha256 = d.source_sha256
cross join lateral jsonb_array_elements(b.data->'lines') l
