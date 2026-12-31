-- Loan calculation, in the database so the pipeline and the Grafana simulator share one implementation.
-- plpgsql only: bodies are checked at call time, and the gold tables are created after the migrations.
-- Execute is granted to PUBLIC by default; the functions run with the caller's rights and only read gold.

-- One loan from its first instalment to its last, with early repayments.
--   p_rate       yearly rate in percent; monthly interest = balance * rate / 12, rounded to the cent
--   p_instalment without insurance; the last instalment absorbs the rounding
--   p_extras     [{"date": "2030-01-15", "amount": 5000, "effect": "shorter"|"lower"}, ...]
--                shorter: same instalment, earlier end. lower: same end, smaller instalment from the next month.
--   p_monthly    added to every instalment from p_monthly_from
--   p_fee_rule   mortgage: 6 months of interest on the repaid capital, at most 3 % of the balance; one-off
--                          repayments only (raising the instalment is not an early repayment)
--                consumer: only once more than 10 000 is repaid early within 12 months; 1 %, or 0.5 % in the last
--                          year; never more than the interest left
--                none
create or replace function gold.loan_plan(
  p_principal numeric, p_rate numeric, p_instalment numeric, p_months integer, p_first_due date,
  p_first_extra_interest numeric default 0, p_insurance numeric default 0, p_fee_rule text default 'none',
  p_extras jsonb default '[]', p_monthly numeric default 0, p_monthly_from date default null
) returns table (
  n integer, due_date date, opening numeric, interest numeric, principal numeric, instalment numeric,
  insurance numeric, extra numeric, fee numeric, closing numeric
) language plpgsql stable as $$
declare
  i          numeric := p_rate / 1200;
  b          numeric := p_principal;
  inst       numeric := p_instalment;
  prev       date := (p_first_due - interval '1 month')::date;
  contract_end date := (p_first_due + make_interval(months => p_months - 1))::date;
  accrued    numeric;
  last_day   date;
  lowered    numeric;
  x          numeric;
  left_months integer;
  horizon    integer := p_months;  -- the last instalment, which absorbs the rounding
  repaid     jsonb := '[]';
  e          record;
begin
  for k in 1..p_months loop
    n := k;
    due_date := (p_first_due + make_interval(months => k - 1))::date;
    opening := b; extra := 0; fee := 0; lowered := 0; accrued := 0; last_day := prev;
    for e in
      select (j ->> 'date')::date as d, (j ->> 'amount')::numeric as amount, coalesce(j ->> 'effect', 'shorter') as effect
      from jsonb_array_elements(p_extras) j
      where (j ->> 'date')::date <= due_date and ((j ->> 'date')::date > prev or k = 1)
      order by 1
    loop
      x := least(e.amount, b);
      continue when x <= 0;
      -- interest runs until the day of the repayment
      accrued := accrued + b * i * greatest(e.d - last_day, 0) / (due_date - prev);
      last_day := greatest(e.d, last_day);
      repaid := repaid || jsonb_build_object('d', e.d, 'x', x);
      fee := fee + case p_fee_rule
        when 'mortgage' then round(least(x * i * 6, b * 0.03), 2)
        when 'consumer' then gold.loan_consumer_fee(repaid, e.d, x, contract_end, inst * (p_months - k + 1) - b)
        else 0 end;
      b := b - x;
      extra := extra + x;
      if e.effect = 'lower' then lowered := lowered + x; end if;
    end loop;
    interest := round(accrued + b * i * (due_date - last_day) / (due_date - prev), 2);
    instalment := case when b = 0 or k = horizon or b + interest <= inst then b + interest else inst end;
    principal := instalment - interest;
    b := b - principal;
    if k = 1 then
      interest := interest + p_first_extra_interest;
      instalment := instalment + p_first_extra_interest;
    end if;
    if p_monthly > 0 and b > 0 and due_date >= coalesce(p_monthly_from, p_first_due) then
      x := least(p_monthly, b);
      repaid := repaid || jsonb_build_object('d', due_date, 'x', x);
      if p_fee_rule = 'consumer' then
        fee := fee + gold.loan_consumer_fee(repaid, due_date, x, contract_end, inst * (p_months - k) - b);
      end if;
      b := b - x;
      extra := extra + x;
    end if;
    insurance := p_insurance;
    closing := b;
    return next;
    exit when b <= 0;
    if lowered > 0 and k < horizon then
      -- keep the end the loan had before this repayment (it may already have been brought forward)
      left_months := horizon - k;
      if i > 0 and (b + lowered) * i < inst then
        left_months := least(left_months, ceil(-ln(1 - (b + lowered) * i / inst) / ln(1 + i) - 0.01)::integer);
      end if;
      left_months := greatest(left_months, 1);
      inst := round(case when i = 0 then b / left_months else b * i / (1 - power(1 + i, -left_months)) end, 2);
      horizon := k + left_months;
    end if;
    prev := due_date;
  end loop;
end $$;

create or replace function gold.loan_consumer_fee(p_repaid jsonb, p_on date, p_amount numeric, p_contract_end date, p_interest_left numeric)
returns numeric language plpgsql immutable as $$
begin
  if (select sum((r ->> 'x')::numeric) from jsonb_array_elements(p_repaid) r
      where (r ->> 'd')::date > (p_on - interval '12 months')::date) <= 10000 then
    return 0;
  end if;
  return round(least(p_amount * case when p_contract_end > (p_on + interval '1 year')::date then 0.01 else 0.005 end,
                     greatest(p_interest_left, 0)), 2);
end $$;

-- What people type in the simulator's boxes: "5 000", "5000,50", "5000 €", empty = 0.
create or replace function gold.loan_amount(p_text text) returns numeric language plpgsql immutable as $$
declare
  t text := replace(regexp_replace(coalesce(p_text, ''), '[\s\u00a0\u202f€]', '', 'g'), ',', '.');
begin
  if t = '' then return 0; end if;
  if t !~ '^\d+(\.\d+)?$' then
    raise exception 'Not an amount: "%". Type it like 5000 or 5000,50.', p_text;
  end if;
  return t::numeric;
end $$;

-- "15/06/2030" or "2030-06-15"; empty = null.
create or replace function gold.loan_date(p_text text) returns date language plpgsql stable as $$
declare
  t text := trim(coalesce(p_text, ''));
begin
  if t = '' then return null; end if;
  if t ~ '^\d{4}-\d{1,2}-\d{1,2}$' then return make_date(split_part(t, '-', 1)::int, split_part(t, '-', 2)::int, split_part(t, '-', 3)::int); end if;
  if t ~ '^\d{1,2}/\d{1,2}/\d{4}$' then return make_date(split_part(t, '/', 3)::int, split_part(t, '/', 2)::int, split_part(t, '/', 1)::int); end if;
  raise exception 'Not a date: "%". Type it like 15/06/2030.', p_text;
exception when datetime_field_overflow then
  raise exception 'Not a date: "%". Type it like 15/06/2030.', p_text;
end $$;

-- The hypothetical one-off payments: an empty or past date means today.
create or replace function gold.loan_extras(p_amounts text[], p_dates text[], p_effect text) returns jsonb language plpgsql stable as $$
begin
  return (select coalesce(jsonb_agg(jsonb_build_object('date', greatest(coalesce(gold.loan_date(d), current_date), current_date),
                                                       'amount', gold.loan_amount(a), 'effect', p_effect)), '[]')
          from unnest(p_amounts, p_dates) as t(a, d) where gold.loan_amount(a) > 0);
end $$;

-- The loan as it stands (scenario = 'planned') and with the hypothetical payments ('simulated').
create or replace function gold.loan_simulate(
  p_loan text, p_amounts text[], p_dates text[], p_monthly text, p_monthly_from text, p_effect text default 'shorter'
) returns table (
  scenario text, n integer, due_date date, opening numeric, interest numeric, principal numeric, instalment numeric,
  insurance numeric, extra numeric, fee numeric, closing numeric
) language plpgsql stable as $$
declare
  l record;
begin
  select * into l from gold.loan g where g.loan = p_loan;
  if not found then return; end if;
  return query
    select 'planned'::text, p.* from gold.loan_plan(l.principal, l.annual_rate, l.instalment, l.months, l.first_due,
      l.first_extra_interest, l.insurance, l.fee_rule, l.early_repayments) p;
  return query
    select 'simulated'::text, p.* from gold.loan_plan(l.principal, l.annual_rate, l.instalment, l.months, l.first_due,
      l.first_extra_interest, l.insurance, l.fee_rule, l.early_repayments || gold.loan_extras(p_amounts, p_dates, p_effect),
      gold.loan_amount(p_monthly), greatest(coalesce(gold.loan_date(p_monthly_from), current_date), current_date)) p;
end $$;

create or replace function gold.loan_simulation_summary(
  p_loan text, p_amounts text[], p_dates text[], p_monthly text, p_monthly_from text, p_effect text default 'shorter'
) returns table (
  end_planned date, end_simulated date, months_gained integer, interest_saved numeric, insurance_saved numeric,
  fees numeric, net_saved numeric, paid_early numeric, instalment_simulated numeric
) language plpgsql stable as $$
begin
  return query
  with s as (select * from gold.loan_simulate(p_loan, p_amounts, p_dates, p_monthly, p_monthly_from, p_effect)),
  t as (
    select s.scenario, max(s.due_date) as last_due, max(s.n) as months, sum(s.interest) as interest,
           sum(s.insurance) as insurance, sum(s.fee) as fee, sum(s.extra) as extra
    from s group by s.scenario
  )
  select a.last_due, b.last_due, a.months - b.months, a.interest - b.interest, a.insurance - b.insurance, b.fee - a.fee,
         a.interest - b.interest + a.insurance - b.insurance - (b.fee - a.fee), b.extra - a.extra,
         -- the usual instalment afterwards: the last one is only a remainder
         (select max(s.instalment) from s where s.scenario = 'simulated' and s.due_date > current_date
            and s.n >= (select coalesce(max(z.n), 0) from s z where z.scenario = 'simulated' and z.extra > 0 and z.n < b.months - 1
                        and gold.loan_amount(p_monthly) = 0) + 1)
  from t a join t b on a.scenario = 'planned' and b.scenario = 'simulated';
end $$;

-- What to know about the typed scenario: contract limits, dates that were moved, payments too large.
create or replace function gold.loan_simulation_notes(
  p_loan text, p_amounts text[], p_dates text[], p_monthly text, p_monthly_from text, p_effect text default 'shorter'
) returns table (note text) language plpgsql stable as $$
declare
  l record;
  minimum numeric;
  owed numeric;
begin
  select * into l from gold.loan g where g.loan = p_loan;
  if not found then return; end if;
  if gold.loan_extras(p_amounts, p_dates, p_effect) = '[]' and gold.loan_amount(p_monthly) = 0 then
    return query select 'Type an amount in the boxes at the top to simulate it.'::text;
    return;
  end if;
  minimum := l.principal * l.min_early_repayment_pct / 100;
  return query
    select format('%s on %s is below the contract''s minimum for one early repayment (%s, unless it pays off the loan). The bank may refuse it.',
                  to_char(gold.loan_amount(a), 'FM999G999G990.00'), to_char(greatest(coalesce(gold.loan_date(d), current_date), current_date), 'DD/MM/YYYY'),
                  to_char(minimum, 'FM999G999G990.00'))
    from unnest(p_amounts, p_dates) t(a, d)
    where gold.loan_amount(a) > 0 and gold.loan_amount(a) <= minimum
      and gold.loan_amount(a) < (select min(s.opening) from gold.loan_simulate(p_loan, '{}', '{}', '', '', 'shorter') s
                                 where s.scenario = 'planned' and s.due_date <= greatest(coalesce(gold.loan_date(d), current_date), current_date) + 31);
  return query
    select format('%s is in the past: counted as today.', d) from unnest(p_amounts, p_dates) t(a, d)
    where gold.loan_amount(a) > 0 and gold.loan_date(d) < current_date;
  select sum(s.extra) filter (where s.scenario = 'simulated') - sum(s.extra) filter (where s.scenario = 'planned') into owed
  from gold.loan_simulate(p_loan, p_amounts, p_dates, '', '', p_effect) s;
  if owed < (select coalesce(sum(gold.loan_amount(a)), 0) from unnest(p_amounts) a) then
    return query select format('More than what is still owed by then: only %s would be needed.', to_char(owed, 'FM999G999G990.00'));
  end if;
  if gold.loan_amount(p_monthly) > 0 and l.fee_rule = 'mortgage' then
    return query select 'Paying more each month means asking the bank to raise the instalment: the contract sets the limits, not checked here.'::text;
  end if;
  return query select 'An estimate: the bank''s own quote decides the exact amounts and fee.'::text;
end $$;
