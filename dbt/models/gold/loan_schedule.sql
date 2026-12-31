{# Every instalment, from gold.loan_plan (migrations/002_loans.sql, also behind the simulator), matched with the statements.
   An instalment is looked for from 3 days before its due date to 10 days after. It is only called missing once the
   account's statements reach past that window: an export taken on the due day often lacks the debit.
   A full replacement: an early repayment shortens the schedule, so stale rows must go. #}
{{ config(materialized='incremental', incremental_strategy='append', on_schema_change='fail', full_refresh=false,
          pre_hook="delete from {{ this }}") }}

with plan as (
  select l.loan, l.label, l.person, l.visibility as owner, l.statement_account, l.statement_label, p.*
  from {{ source('silver', 'loan') }} l
  cross join lateral gold.loan_plan(l.principal, l.annual_rate, l.instalment, l.months, l.first_due, l.first_extra_interest,
                                    l.insurance, l.fee_rule, l.early_repayments) p
),
coverage as (
  select account, min(booking_date) as first_day, max(booking_date) as last_day
  from {{ ref('bank_transaction') }} group by account
)
select
  p.loan, p.n, p.label, p.person, p.owner, p.due_date,
  p.opening::numeric(14,2) as opening, p.interest::numeric(12,2) as interest, p.principal::numeric(12,2) as principal,
  p.instalment::numeric(12,2) as instalment, p.insurance::numeric(12,2) as insurance, p.extra::numeric(14,2) as extra,
  p.fee::numeric(12,2) as fee, p.closing::numeric(14,2) as closing,
  case
    when p.statement_label is null then 'not_checked'
    -- the bank debits the insurance with the instalment (consumer loans) or separately (mortgages)
    when m.amount in (p.instalment, p.instalment + p.insurance) then 'seen'
    when m.amount is not null then 'different'
    when c.first_day <= p.due_date - 3 and c.last_day > p.due_date + 10 then 'missing'
    else 'not_covered'
  end as statement_status,
  m.booking_date as statement_date,
  m.amount::numeric(12,2) as statement_amount
from plan p
left join lateral (
  select min(first_day) as first_day, max(last_day) as last_day from coverage
  where p.statement_account is null or account = p.statement_account
) c on true
left join lateral (
  select t.booking_date, -t.amount as amount
  from {{ ref('bank_transaction') }} t
  where p.statement_label is not null and t.amount < 0 and t.label_clean ~* p.statement_label
    and (p.statement_account is null or t.account = p.statement_account)
    and t.booking_date between p.due_date - 3 and p.due_date + 10
  order by (-t.amount in (p.instalment, p.instalment + p.insurance)) desc, abs(t.booking_date - p.due_date)
  limit 1
) m on true
