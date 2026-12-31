{# Where each month of work goes: URSSAF, VAT, income tax and what is left. An estimate, not an assessment.

   Rules used (see the dashboard's notes for the official pages):
   - VAT: 20 % on work done from the month the year's declared (cash) turnover passed 41 250 EUR, and for good after that
     (or from `vat_since` of business.yaml). `included` takes it out of the invoiced amount, `on_top` adds it.
     An invoice that already charges VAT keeps its own figure.
   - Income tax: progressive scale of 2025 income (the latest published) on 66 % of the year's receipts (micro-BNC),
     on top of `other_income`, for `tax_parts`. No decote, no quotient-familial cap. The year of an invoice is the
     year it is declared, or expected to be. The year's average rate is then applied to each invoice.
   - Versement liberatoire already paid counts as income tax paid.
   - CFE is not included. #}
{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='entity', on_schema_change='fail', full_refresh=false) }}

with settings as (
  select e.alias as entity, e.person, e.visibility as owner, s.vat_since,
         coalesce(s.tax_parts, 1) as parts, coalesce(s.other_income, 0) as other_income
  from {{ source('silver', 'business_entity') }} e
  left join {{ source('silver', 'business_tax_setting') }} s on s.alias = e.alias
),
running as (
  select entity, period, sum(turnover) over (partition by entity, date_trunc('year', period) order by period) as ytd
  from {{ ref('urssaf_declaration') }}
),
vat_start as (
  select s.entity, coalesce(s.vat_since, min(r.period)) as since
  from settings s left join running r on r.entity = s.entity and r.ytd > 41250
  group by s.entity, s.vat_since
),
last_declared as (
  select entity, max(period) as period from {{ ref('urssaf_declaration') }} group by entity
),
social_rate as (
  select distinct on (entity) entity,
         sum(coalesce(contributions_rate, 0) * turnover + coalesce(cfp_rate, 0) * turnover) over w
           / nullif(sum(turnover) over w, 0) / 100 as rate
  from {{ ref('urssaf_declaration_line') }}
  window w as (partition by entity, period)
  order by entity, period desc
),
lag as (
  select entity, percentile_disc(0.5) within group (order by lag_months) as months
  from {{ ref('invoice_declaration_match') }} group by entity
),
work as (
  select i.entity,
         date_trunc('month', coalesce(i.service_start, i.issue_date))::date as month,
         i.amount_ht, i.amount_total, i.vat_rate,
         d.period is not null as paid_by_client,
         extract(year from coalesce(d.period, greatest(
           (date_trunc('month', i.issue_date) + make_interval(months => coalesce(l.months, 1)))::date,
           (ld.period + interval '1 month')::date,
           date_trunc('month', i.issue_date)::date)))::integer as receipt_year,
         case when d.period is null then i.amount_ht * coalesce(r.rate, 0) else d.contributions + d.cfp end as social,
         coalesce(d.vl_tax, 0) as vl
  from {{ ref('invoice') }} i
  left join {{ ref('invoice_declaration_match') }} m using (entity, invoice_number)
  left join {{ ref('urssaf_declaration') }} d on d.entity = i.entity and d.period = m.declaration_period
  left join lag l on l.entity = i.entity
  left join last_declared ld on ld.entity = i.entity
  left join social_rate r on r.entity = i.entity
),
with_vat as (
  select w.*, mode.vat_mode,
         case when w.vat_rate > 0 then w.amount_total - w.amount_ht
              when w.month < v.since or v.since is null then 0
              when mode.vat_mode = 'on_top' then round(w.amount_ht * 0.20, 2)
              else round(w.amount_ht / 6, 2) end as vat
  from work w
  join vat_start v on v.entity = w.entity
  cross join (values ('included'), ('on_top')) as mode(vat_mode)
),
based as (
  select *,
         case when vat_rate = 0 and vat_mode = 'included' then amount_ht - vat else amount_ht end as base
  from with_vat
),
years as (
  select b.entity, b.vat_mode, b.receipt_year, sum(b.base) as receipts, s.parts, s.other_income
  from based b join settings s using (entity)
  group by b.entity, b.vat_mode, b.receipt_year, s.parts, s.other_income
),
taxable as (
  select entity, vat_mode, receipt_year, receipts, parts, side.kind, side.income / parts as per_part
  from years
  cross join lateral (values ('with', other_income + receipts * 0.66), ('without', other_income)) as side(kind, income)
),
scaled as (
  select entity, vat_mode, receipt_year, receipts, kind,
         parts * (0.11 * greatest(0, least(per_part, 29579) - 11600)
                + 0.30 * greatest(0, least(per_part, 84577) - 29579)
                + 0.41 * greatest(0, least(per_part, 181917) - 84577)
                + 0.45 * greatest(0, per_part - 181917)) as tax
  from taxable
),
yearly as (
  select entity, vat_mode, receipt_year,
         sum(case when kind = 'with' then tax else -tax end) / nullif(max(receipts), 0) as rate
  from scaled group by entity, vat_mode, receipt_year
),
rates as (
  {# a year that has only begun has too few receipts to give its rate: never below the year before #}
  select y.entity, y.vat_mode, y.receipt_year,
         case when y.receipt_year >= extract(year from current_date) then greatest(y.rate, p.rate) else y.rate end as rate
  from yearly y
  left join yearly p on p.entity = y.entity and p.vat_mode = y.vat_mode and p.receipt_year = y.receipt_year - 1
),
per_invoice as (
  select b.entity, b.month, b.vat_mode, b.paid_by_client, b.amount_total, b.vat, b.vl,
         round(b.social, 2) as social,
         round(b.base * coalesce(r.rate, 0), 2) as income_tax,
         case when b.vat_rate = 0 and b.vat_mode = 'on_top' then b.amount_ht + b.vat else b.amount_total end as billed
  from based b
  left join rates r on r.entity = b.entity and r.vat_mode = b.vat_mode and r.receipt_year = b.receipt_year
),
parts as (
  select p.entity, p.month, p.vat_mode, x.part, sum(x.amount) as amount
  from per_invoice p
  cross join lateral (values
    ('urssaf_paid',     case when p.paid_by_client then p.social else 0 end),
    ('urssaf_due',      case when p.paid_by_client then 0 else p.social end),
    ('vat_due',         p.vat),
    ('income_tax_paid', p.vl),
    ('income_tax_due',  p.income_tax - p.vl),
    ('kept',            p.billed - p.vat - p.social - p.income_tax),
    ('received',        case when p.paid_by_client then p.amount_total else 0 end)
  ) as x(part, amount)
  group by p.entity, p.month, p.vat_mode, x.part
)
select p.entity, p.month, p.vat_mode, p.part, s.person, s.owner, p.amount::numeric(14,2) as amount
from parts p join settings s using (entity)
