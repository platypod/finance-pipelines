# finance-pipelines

Instrumented, contract-bound data pipelines for the platypod finance platform.
Design: [`../docs/plans/finance-data-platform.md`](../docs/plans/finance-data-platform.md).
Deployed by [`stack/src/finance`](../stack/src/finance/README.md).

```
contracts/*.odcs.yaml   ODCS contracts — THE source of truth (hand-written)
migrations/*.sql        schemas, grants, ops tables (hand-written plumbing)
dbt/models/**/*.sql     transformation logic, one SELECT per dataset (hand-written)
generated/ddl/*.sql     \
dbt/models/**/*.yml     / GENERATED from the contracts — never edited (`make check` fails on drift)
src/platypod_pipeline/core/     the wrapper: OTel + OpenLineage + contract tests around every job, shared ingest/publish helpers
src/platypod_pipeline/domains/  one package per data kind (payslips, bank, business, loans, heartbeat): parsers, `pipeline.py` (`run()`), `publish.py` (metric catalogue)
```

## How a pipeline runs

`pp run <name>` → `pipeline_run()` opens an OTel trace, emits OpenLineage
START/COMPLETE/FAIL (stored in `ops.openlineage_event`, optionally POSTed to
`OPENLINEAGE_URL`), logs the run in `ops.pipeline_run`, runs steps, runs `dbt-ol`
nested under its OpenLineage run, then `datacontract test`s the outputs; a violation
fails the run. Orchestrator-agnostic: CronJob, Kestra or a shell all work (pass
`TRACEPARENT` to continue a trace).

## Payslips (phase 1)

`pp run payslips` reads `<year>/<YYYYMM>.pdf` under `PAYSLIPS_DIR` (read-only NAS mount),
parses each new file (SHA-256 key) into `bronze.payslip_file` / `bronze.payslip_line_raw`,
runs the dbt models (`silver.payslip`, `silver.payslip_line`, `gold.income_monthly`,
`gold.contributions_monthly`) and gates on the contracts. Dashboard:
`pp run payslips` ends with a **publish** step (`domains/payslips/publish.py`): once the contracts pass, the gold figures
are pushed as `finance.payslip.*` gauges (one sample per payslip, mid-month, `owner=$FINANCE_OWNER`) to the
OTel gateway, which routes them to the `finance` Mimir tenant, where the shared Grafana shows them per user
(dashboard: `stack/src/observability/files/dashboards/finance/payslips.json`, PromQL). The step is skipped
unless `FINANCE_OWNER` and `OTEL_EXPORTER_OTLP_ENDPOINT` are set. An optional SQL dashboard for a dedicated
Grafana lives in `stack/src/finance/files/dashboards/payslips.json`. Metric catalogue: `INCOME_METRICS`,
`LEAVE_METRIC`, `CONTRIBUTION_METRIC` in `domains/payslips/publish.py` (names, units, source gold columns; guarded by a test).

Parsing facts:
- **Three layouts**: `silae` (incl. multi-page ones whose table continues over pages), `modern` (page 1 is an
  unreadable visual summary, the table is on pages 2+) and `signed` (amounts signed in place). Numbers are bucketed
  into columns by their right edge, so the parsers work on word *positions* (`payslips/words.py`), not flowing text.
- **Files without a text layer** (printed to PDF as outlines): OCR via `pdftoppm` + `tesseract` (image installs
  `fra`), retried with other dpi/psm until the arithmetic checks pass. Without the binaries such a file is `needs_ocr`.
- **Self-checking**: every file must satisfy period == file name, contribution lines sum
  to the printed totals, and `net paid = net before tax - PAS`. A failing file is stored
  as `status='review'` and kept out of silver. A review file in the middle of the series trips the silver "no
  missing month" rule; one at the END is not a gap, so the run explicitly fails (`NeedsAttention`) after loading
  and publishing everything else, until a parsed file exists for that period. Year-to-date gross printed on the
  payslips matches the figure recomputed from the months whenever it is printed.
- **Privacy**: parsers read only finance fields. NIR, IBAN and address are never extracted
  (they are present in the PDFs). Tests use invented numbers; the real archive is only
  touched by the optional corpus test (`PAYSLIPS_DIR=… pytest tests/test_payslips_corpus.py`).
- Parser change → bump `PARSER_VERSION`; with `PAYSLIPS_REPARSE=1` (set in the CronJob) files stored by an older version are re-parsed.
- **Gross decomposition**: the gross-section elements are classified as `base_salary`, `bonus` (primes, commissions), `time_off` (leave/RTT payouts and the absence lines that offset them, sick pay), `back_pay` (rappels), `other_pay`; the value-sharing bonus, printed outside the gross, is `bonus_exempt`. A contract rule and a parser check require the elements to add up to the printed gross (this caught a dropped minus sign).
- **Views**: `gold.payslip_measure` holds every flow (gross, net, tax, contributions, employer cost, pay elements, contributions by category) as the month, the calendar year to date and the rolling 12 months, dense (zero months are rows) and NULL where a window has an unprinted figure. The dashboard's View switch (`dashboards/build_payslips_dashboard.py`) selects the metric-name prefix `` / `ytd_` / `r12_`.
- Known gaps: OCR'd months can lack some totals-table fields (`taxable_net`, hours,
  employer cost), and the employer cost is not printed on newer payslips (columns are
  nullable). `Prime de partage de la valeur` / `Indemnités non soumises` stay in category
  `other`.

## Bank statements

`pp run bank` ingests Crédit Agricole CSV exports (several accounts per file; ISO-8859-1, `;`, decimal commas).
Exports overlap (rolling ~13-month window): files are keyed by SHA-256, and operations are de-duplicated by
(account, dates, label, amount) with an occurrence index, so two identical purchases on one day both count.
Only the last four digits of an account number are stored; holder names are never read. The only balance in the
file is one "Solde au" anchor per account: month-end balances are rebuilt from the latest one
taken on a day without operations (a working day's balance only holds what was booked before the download). If two
exports disagree beyond that (a missing or duplicated row), the run loads and publishes everything, then fails to alert.

Private inputs live next to the statements (`BANK_DIR`, never in this repo):

| File | Purpose |
|---|---|
| `accounts.yaml` | one entry per account: `alias`, `bank: ca`, `last4`, `kind` (current/savings), `person` (a login, or `joint`), `visibility` (a login, or `group:<name>`) |
| `rules.yaml` | optional private rules, evaluated before the generic `reference/default-rules.yaml` (priority = order); match on `label` (PostgreSQL ARE regex), `family`, `account`, `amount_min/max` |
| `overrides.csv` | one-off fixes by `txn_id` or by date/amount/label: `category,subcategory,necessity` win over everything, incl. the transfer pairing |

Classification order: override, paired own-account transfer (same amount, opposite sign, within 3 days) → first
matching rule → defaults (unmatched transfers to/from other people are *excluded* from spend and income and listed for
review; other credits are `income/other_income`; the rest is `uncategorized`). The vocabulary is `reference/taxonomy.yaml`
(category/subcategory, necessity essential|comfort|luxury; copies in the contracts are checked by a test).

Two labels decide who sees what: `owner` = who may read a series (a login, or `group:finance` = members of the LLDAP group
`finance_user`, via the scope shim's `groupOwners`), `person` = whose figures they are (the dashboards' Person filter).
Mimir only receives monthly aggregates; transaction labels stay in Postgres. Samples are immutable and Mimir rejects
future-stamped ones, so a month is published only once it is over **plus 5 days** (late card operations); the running
month appears in the dashboards in the first days of the next one. `make sync-bank` mirrors the inputs to the
apps share the cluster reads.

## Business (micro-entrepreneur, France)

`pp run business` reads every PDF of each business under `BUSINESS_DIR`: invoices (two templates) and URSSAF
declarations (the "récapitulatif" and the older "accusé de réception"). What a document is and which month it covers
come from its content; file names are ignored. The private `business.yaml` sits next to the documents:

```yaml
businesses:
  - alias: alice-freelance   # table and series key
    person: alice            # whose business (login)
    visibility: alice        # who may see its figures: login or group:<name>
    folder: alice            # every PDF under it, any depth
```

- **Cash basis**: declared turnover is what was *paid* that month (usually two months after the invoice), rounded to
  whole euros. `silver.invoice_declaration_match` pairs them first in, first out on the rounded amount; a declaration
  covering several invoices stays unmatched and is reported.
- **Pending and forecast** (`gold.business_pending`): invoices not yet declared, at the rates printed on the latest
  declaration. A snapshot, stamped with the run time.
- **Self-checks**: invoice totals add up; declaration components match the total, the printed rates and the amount
  paid. A failing file is `review` and stays out of silver. Missing invoice numbers, unread files and declarations
  with no invoice fail the run after everything good has been loaded and published.
- **Tax estimate** (`gold.business_split`): each month of work cut into URSSAF, VAT, income tax and what is kept, both
  with VAT taken out of the invoiced amount and added on top. VAT starts the month the year's declared turnover passes
  41 250 €; income tax is the 2025 scale on 66 % of receipts. Thresholds, rates and brackets are written in
  `dbt/models/gold/business_split.sql`: **revisit them every year**. No VAT or income-tax payment is read, so only
  URSSAF and the versement libératoire count as paid. Optional keys per business in `business.yaml`: `vat_since`,
  `tax_parts`, `other_income`. Published as a snapshot with the month as a label.
- Monthly figures exist only for months that have data (samples are immutable: a premature zero could not be fixed).
  Invoiced figures are published 15 days after the month ends.
- **Privacy**: no IBAN, BIC, address, e-mail or SIRET is extracted. Tests use invented documents.
- Dashboard: "Finance - Business", generated by `dashboards/build_business_dashboard.py` (its notes: `dashboards/business_notes.md`). `make sync-business`
  mirrors the documents to the share the cluster reads.
- Not covered yet: CFE and the yearly income-tax notice (no sample documents), turnover ceilings, bank receipts.

## Loans

`pp run loans` reads one private file, `loans.yaml` (format: the docstring of `domains/loans/reference.py`), typed by hand
from the loan papers and mirrored with `make sync-loans`. The PDFs are never read. Run it after `pp run bank`.

- **One calculation**: `gold.loan_plan` (`migrations/002_loans.sql`) builds the whole schedule, past and future. dbt stores it in
  `gold.loan_schedule`; the dashboard's simulator calls it again with the hypothetical payments (`gold.loan_simulate`).
- **Proven against the bank**: `checks` lists balances printed on the bank's own table. Terms that do not reproduce them to
  the cent are refused and the previous ones stay.
- **Checked against the statements**: each past instalment is looked for on the account. A missing or different one fails the
  run after everything is loaded: usually an early repayment to declare under `early_repayments`.
- **Early repayments**: `shorter` keeps the instalment, `lower` keeps the end date. Interest is split at the day of the
  repayment. Fees follow the usual French terms (`fee_rule`): the bank's quote is what counts.
- Not published to Mimir, which refuses future dates. Dashboard: "Finance - Loans", generated by
  `dashboards/build_loans_dashboard.py`.
- Not covered: variable rates, instalments that change by contract, payment holidays, capped or decreasing insurance.

## Releasing

CI (`.github/workflows`): `test.yml` on every push/PR (contracts valid, generated files in sync, unit + integration
tests against a Postgres service); `build.yml` on a `vX.Y.Z` tag (tests first, then a multi-arch amd64/arm64 image
to `ghcr.io/platypod/finance-pipelines`, public). Release = `git tag vX.Y.Z && git push origin vX.Y.Z`, then bump
`finance.image` in `stack/apps/base/values/finance.yaml` (no Flux image automation yet).

Gotcha: a global `*.sql` gitignore silently dropped the dbt models and migrations on the first import (CI on a clean
checkout caught it); `.gitignore` now re-includes the SQL that is source.

## Dev loop

```sh
make install            # venv + editable install
make check              # contracts valid + generated files in sync
make test               # unit tests (no DB)
make test-integration   # throwaway Postgres: heartbeat + payslip pipeline (synthetic data), lineage, violations
```

Adding a dataset: write `contracts/<layer>.<name>.odcs.yaml` → `make generate` →
write `dbt/models/<layer>/<name>.sql` (`incremental`, `unique_key`,
`on_schema_change='fail'`, `full_refresh=false`; cast columns to the contract's
types) → add a domain under `src/platypod_pipeline/domains/<name>/` with a `pipeline.py` exposing `run()` (`pp run <name>`); shared plumbing (`core/ingest.py`, `core/publish_base.py`) is reused, not copied.

## Gotchas (found the hard way)

- The contract exporter must be given the server (`pp generate` does) or dbt types
  come out Snowflake-style (`NUMBER(10,2)`).
- Model columns must match the contract's types exactly (`numeric(12,3)`, not bare
  `numeric`) — `on_schema_change='fail'` refuses otherwise. That is the point.
- `datacontract` needs the `[postgres]` extra and `DATACONTRACT_POSTGRES_*` env (set
  by the wrapper from the role credentials).
- DDL is create-only: a changed contract on an existing table needs a hand-written
  migration (shows up as schema drift in `pp test`).
