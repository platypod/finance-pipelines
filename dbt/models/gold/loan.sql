{# Loan terms for the dashboard and its simulator (Grafana reads gold only). A full replacement: loans.yaml is the truth. #}
{{ config(materialized='incremental', incremental_strategy='append', on_schema_change='fail', full_refresh=false,
          pre_hook="delete from {{ this }}") }}

select loan, label, person, visibility as owner, principal, annual_rate, months, instalment, insurance, upfront_fees,
       first_due, first_extra_interest, fee_rule, min_early_repayment_pct, early_repayments
from {{ source('silver', 'loan') }}
