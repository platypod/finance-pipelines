{# Monthly business figures. Invoiced figures sit on the month of service, URSSAF figures on the declared month.
   Only months that have data get a row: a month whose invoice or declaration is not in yet is unknown, not zero
   (published samples are immutable, so a premature zero could never be corrected). #}
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='period', on_schema_change='fail', full_refresh=false) }}

with who as (
  select alias as entity, person, visibility as owner from {{ source('silver', 'business_entity') }}
),
invoices as (
  select w.person, w.owner, date_trunc('month', i.service_end)::date as period, sum(i.amount_ht) as amount, sum(i.days) as days
  from {{ ref('invoice') }} i join who w using (entity)
  group by 1, 2, 3
),
declarations as (
  select w.person, w.owner, d.period, sum(d.turnover) as turnover, sum(d.contributions) as contributions, sum(d.cfp) as cfp,
         sum(d.vl_tax) as vl_tax, sum(d.total_due) as total
  from {{ ref('urssaf_declaration') }} d join who w using (entity)
  group by 1, 2, 3
),
flows as (
  select period, 'invoiced_ht' as measure, person, owner, amount as value from invoices
  union all select period, 'days_worked', person, owner, days from invoices
  union all select period, 'turnover_declared', person, owner, turnover from declarations
  union all select period, 'urssaf_contributions', person, owner, contributions from declarations
  union all select period, 'urssaf_cfp', person, owner, cfp from declarations
  union all select period, 'income_tax_vl', person, owner, vl_tax from declarations
  union all select period, 'urssaf_total', person, owner, total from declarations
  union all select period, 'net_after_charges', person, owner, turnover - total from declarations
),
ratios as (
  select period, 'daily_rate' as measure, person, owner, amount / nullif(days, 0) as value from invoices
  union all select period, 'effective_charge_rate', person, owner, total * 100 / nullif(turnover, 0) from declarations
  union all select date_trunc('month', i.service_end)::date, 'payment_lag', w.person, w.owner, avg(m.lag_months)
  from {{ ref('invoice_declaration_match') }} m
  join {{ ref('invoice') }} i using (entity, invoice_number)
  join who w using (entity)
  group by 1, 3, 4
),
windowed as (
  select period, measure, person, owner, value,
         sum(value) over (partition by measure, person, owner, extract(year from period) order by period) as ytd_value,
         case when min(period) over (partition by measure, person, owner) <= period - interval '11 months'
              then sum(value) over (partition by measure, person, owner order by period
                                    range between interval '11 months' preceding and current row) end as r12_value
  from flows
)
select period, measure, person, owner, value::numeric(14,2) as value, ytd_value::numeric(14,2) as ytd_value,
       r12_value::numeric(14,2) as r12_value
from windowed
union all
select period, measure, person, owner, value::numeric(14,2), null::numeric(14,2), null::numeric(14,2)
from ratios
