{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='entity', on_schema_change='fail', full_refresh=false) }}

{# Micro-entrepreneurs declare on a cash basis, so an invoice shows up in the declaration of the month it was paid.
   Declared turnover is rounded to whole euros: match the n-th invoice of an amount to the n-th declaration of that
   amount (first in, first out). A declaration covering several invoices stays unmatched rather than guessed. #}
with invoices as (
  select entity, invoice_number, issue_date, round(amount_total) as amount,
         row_number() over (partition by entity, round(amount_total) order by issue_date, invoice_number) as n
  from {{ ref('invoice') }}
),
declarations as (
  select entity, period, turnover as amount,
         row_number() over (partition by entity, turnover order by period) as n
  from {{ ref('urssaf_declaration') }}
)
select
  i.entity,
  i.invoice_number,
  d.period as declaration_period,
  ((extract(year from d.period) - extract(year from i.issue_date)) * 12
    + extract(month from d.period) - extract(month from i.issue_date))::integer as lag_months
from invoices i
join declarations d on d.entity = i.entity and d.amount = i.amount and d.n = i.n
  and d.period >= date_trunc('month', i.issue_date)
