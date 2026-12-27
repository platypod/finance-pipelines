{# Invoiced but not yet declared: the URSSAF payments still to come, at the rates of the latest declaration.
   The next one is expected in the month given by the usual invoice-to-declaration lag, never before the month
   following the latest declaration. #}
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='entity', on_schema_change='fail', full_refresh=false) }}

with rates as (
  select distinct on (entity) entity, period as last_period,
         sum(coalesce(contributions_rate, 0) * turnover) over w / nullif(sum(turnover) over w, 0)
         + sum(coalesce(cfp_rate, 0) * turnover) over w / nullif(sum(turnover) over w, 0)
         + sum(coalesce(vl_rate, 0) * turnover) over w / nullif(sum(turnover) over w, 0) as rate
  from {{ ref('urssaf_declaration_line') }}
  window w as (partition by entity, period)
  order by entity, period desc
),
lag as (
  select entity, percentile_disc(0.5) within group (order by lag_months) as months
  from {{ ref('invoice_declaration_match') }} group by entity
),
pending as (
  select i.entity, i.amount_total,
         greatest((date_trunc('month', i.issue_date) + make_interval(months => coalesce(l.months, 1)))::date,
                  (r.last_period + interval '1 month')::date) as expected_period
  from {{ ref('invoice') }} i
  left join {{ ref('invoice_declaration_match') }} m using (entity, invoice_number)
  left join lag l on l.entity = i.entity
  left join rates r on r.entity = i.entity
  where m.invoice_number is null
),
totals as (
  select entity, count(*) as n, sum(amount_total) as amount, min(expected_period) as next_period
  from pending group by entity
),
next_due as (
  select p.entity, sum(p.amount_total) as amount
  from pending p join totals t on t.entity = p.entity and t.next_period = p.expected_period
  group by p.entity
)
select
  e.alias as entity,
  e.person,
  e.visibility as owner,
  coalesce(t.n, 0)::integer as pending_invoices,
  coalesce(t.amount, 0)::numeric(14,2) as pending_turnover,
  r.rate::numeric(6,3) as charge_rate,
  (coalesce(t.amount, 0) * r.rate / 100)::numeric(14,2) as set_aside,
  t.next_period,
  (coalesce(n.amount, 0) * r.rate / 100)::numeric(14,2) as next_payment
from {{ source('silver', 'business_entity') }} e
left join totals t on t.entity = e.alias
left join next_due n on n.entity = e.alias
left join rates r on r.entity = e.alias
