"""Loans on INVENTED terms: the SQL calculation against an independent one, the simulator, and the pipeline end to end."""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

import psycopg
import pytest
from bank_fixtures import account_block, export, row

from platypod_pipeline.core import db
from platypod_pipeline.core.config import Settings
from platypod_pipeline.core.ingest import NeedsAttention
from platypod_pipeline.core.migrate import migrate
from platypod_pipeline.domains.bank import pipeline as bank
from platypod_pipeline.domains.loans import pipeline as loans
from platypod_pipeline.domains.loans import reference

CENT = Decimal("0.01")
TABLES = ["gold.loan_schedule", "gold.loan", "silver.loan", "gold.bank_transaction_detail", "gold.bank_measure",
          "silver.bank_transaction_category", "silver.bank_transaction", "silver.bank_balance", "silver.bank_override",
          "silver.bank_rule", "silver.bank_account", "bronze.bank_transaction_raw", "bronze.bank_file"]
HOUSE = """
  - alias: house
    label: House
    person: joint
    visibility: group:finance
    principal: 200000
    annual_rate: 3
    months: 240
    instalment: 1109.20
    insurance: 30
    first_due: {first_due}
    fee_rule: mortgage
    min_early_repayment_pct: 10
"""


def cents(x):
    return Decimal(x).quantize(CENT, ROUND_HALF_UP)


def reference_schedule(principal, rate, instalment, months):
    """The textbook table, written without looking at the SQL."""
    balance, out = Decimal(principal), []
    for n in range(1, months + 1):
        interest = cents(balance * Decimal(rate) / 1200)
        capital = balance if n == months or balance + interest <= Decimal(instalment) else Decimal(instalment) - interest
        balance -= capital
        out.append((n, interest, capital, balance))
        if balance == 0:
            break
    return out


# --- loans.yaml (no database) ---

def write(tmp_path, body):
    (tmp_path / "loans.yaml").write_text("loans:\n" + body)
    return tmp_path / "loans.yaml"


def test_loans_yaml_defaults(tmp_path):
    (loan,) = reference.load_loans(write(tmp_path, HOUSE.format(first_due="2025-01-05")))
    assert loan["upfront_fees"] == 0 and loan["early_repayments"] == [] and loan["statement_label"] is None


def test_every_mistake_is_reported_at_once(tmp_path):
    body = HOUSE.format(first_due="soon").replace("group:finance", "Everyone!").replace("fee_rule: mortgage", "fee_rule: bank\n    colour: red")
    with pytest.raises(reference.ReferenceError) as exc:
        reference.load_loans(write(tmp_path, body))
    for expected in ("first_due", "visibility", "fee_rule", "colour"):
        assert expected in str(exc.value)


def test_a_missing_first_date_is_named(tmp_path):
    with pytest.raises(reference.ReferenceError, match="missing first_due"):
        reference.load_loans(write(tmp_path, HOUSE.format(first_due="")))


# --- database ---

@pytest.fixture(scope="module")
def settings():
    s = Settings()
    migrate(s)
    migrate(s)  # the functions are replaced on every deploy
    yield s
    clear(s)


def clear(s):
    with db.connect(s, "admin") as conn:
        for t in TABLES:
            conn.execute(f"delete from {t}")


@pytest.fixture
def folder(tmp_path, settings, monkeypatch):
    clear(settings)
    monkeypatch.setenv("LOANS_DIR", str(tmp_path))
    monkeypatch.setenv("BANK_DIR", str(tmp_path))
    return tmp_path


def q(settings, sql, *args):
    with db.connect(settings, "transform") as conn:
        return conn.execute(sql, args).fetchall()


def plan(settings, extras="[]", monthly=0, start=None, rule="none", terms=(200000, 3, "1109.20", 240, dt.date(2025, 1, 5))):
    return q(settings, "select n, due_date, interest, principal, instalment, extra, fee, closing from gold.loan_plan(%s, %s, %s, %s, %s, 0, 30, %s, %s::jsonb, %s, %s)",
             *terms, rule, extras, monthly, start)


@pytest.mark.integration
@pytest.mark.parametrize("terms", [(200000, 3, "1109.20", 240), (9000, "5.25", "268.92", 36), (6000, 0, "500.00", 12)])
def test_the_schedule_matches_an_independent_calculation(settings, terms):
    got = [(n, i, p, c) for n, _, i, p, _, _, _, c in plan(settings, terms=(*terms, dt.date(2025, 1, 31)))]
    assert got == reference_schedule(*terms) and len(got) == terms[3]


@pytest.mark.integration
def test_month_ends_do_not_drift(settings):
    dates = [r[1] for r in plan(settings, terms=(9000, "5.25", "268.92", 36, dt.date(2025, 1, 31)))]
    assert dates[1] == dt.date(2025, 2, 28) and dates[2] == dt.date(2025, 3, 31)


@pytest.mark.integration
def test_one_off_repayment_shorter_or_lower(settings):
    base = plan(settings)
    opening_13 = base[11][7]
    extra = '[{"date": "2026-01-05", "amount": 50000, "effect": "%s"}]'  # on the 13th due date: a full month of interest
    shorter, lower = plan(settings, extra % "shorter", rule="mortgage"), plan(settings, extra % "lower", rule="mortgage")
    assert shorter[12][2] == cents(opening_13 * 3 / 1200) and shorter[12][5] == 50000
    # 6 months of interest at 3 % on 50 000, below 3 % of the balance
    assert shorter[12][6] == 750 == lower[12][6]
    # same instalment, earlier end; as computed by the independent schedule from the balance left
    after = reference_schedule(shorter[12][7], 3, "1109.20", 227)
    assert [r[7] for r in shorter[13:]] == [r[3] for r in after] and len(shorter) == 13 + len(after) < 240
    # same end, smaller instalment
    assert len(lower) == 240 and lower[13][4] < Decimal("1109.20") and abs(lower[-1][4] - lower[13][4]) < 2
    assert lower[-1][7] == 0 and sum(r[3] + r[5] for r in lower) == 200000


@pytest.mark.integration
def test_interest_is_split_at_the_day_of_the_repayment(settings):
    r = plan(settings, '[{"date": "2025-01-20", "amount": 50000}]')[1]  # 15 days of 31 before it
    expected = Decimal(plan(settings)[0][7]) * 3 / 1200 * 15 / 31 + (Decimal(plan(settings)[0][7]) - 50000) * 3 / 1200 * 16 / 31
    assert r[2] == cents(expected)


@pytest.mark.integration
def test_lower_after_shorter_keeps_the_shortened_end(settings):
    one = '{"date": "2026-01-05", "amount": 50000, "effect": "shorter"}'
    two = '{"date": "2027-01-05", "amount": 10000, "effect": "lower"}'
    assert len(plan(settings, f"[{one}, {two}]")) == len(plan(settings, f"[{one}]"))


@pytest.mark.integration
def test_monthly_extra_and_full_repayment(settings):
    more = plan(settings, monthly=200, start=dt.date(2026, 1, 1), rule="mortgage")
    assert more[11][5] == 0 and more[12][5] == 200 and len(more) < 240 and more[-1][7] == 0
    assert sum(r[6] for r in more) == 0  # raising the instalment is not an early repayment
    paid_off = plan(settings, '[{"date": "2026-01-05", "amount": 999999}]', rule="mortgage")
    assert len(paid_off) == 13 and paid_off[-1][7] == 0 and paid_off[-1][5] == plan(settings)[11][7]


@pytest.mark.integration
def test_consumer_fee_only_above_10000_in_12_months(settings):
    terms = (30000, 4, "677.37", 48, dt.date(2025, 1, 5))
    fee = lambda extras: sum(r[6] for r in plan(settings, extras, rule="consumer", terms=terms))
    assert fee('[{"date": "2025-06-05", "amount": 10000}]') == 0
    assert fee('[{"date": "2025-06-05", "amount": 10001}]') == Decimal("100.01")
    # the second one passes the threshold with the first; a year later it no longer does
    assert fee('[{"date": "2025-06-05", "amount": 6000}, {"date": "2025-12-05", "amount": 5000}]') == 50
    assert fee('[{"date": "2025-06-05", "amount": 6000}, {"date": "2026-06-06", "amount": 5000}]') == 0
    # 0.5 % in the last year of the contract
    assert fee('[{"date": "2028-01-05", "amount": 7000}]') == 0
    big = (60000, 4, "1354.74", 48, dt.date(2025, 1, 5))
    last_year = plan(settings, '[{"date": "2028-01-05", "amount": 10001}]', rule="consumer", terms=big)
    assert sum(r[6] for r in last_year) == Decimal("50.01")


@pytest.mark.integration
def test_what_people_type(settings):
    amounts = ["5000", "5 000,50", "5 000 €", "", None]
    assert [q(settings, "select gold.loan_amount(%s)", a)[0][0] for a in amounts] == [5000, Decimal("5000.50"), 5000, 0, 0]
    assert [q(settings, "select gold.loan_date(%s)", d)[0][0] for d in ("15/06/2030", "2030-06-15", "")] == [dt.date(2030, 6, 15)] * 2 + [None]
    for sql, bad in (("select gold.loan_amount(%s)", "lots"), ("select gold.loan_date(%s)", "June"), ("select gold.loan_date(%s)", "31/02/2030")):
        with pytest.raises(psycopg.Error, match="Not a"):
            q(settings, sql, bad)


def started(months_ago):
    today = dt.date.today()
    m = today.year * 12 + today.month - 1 - months_ago
    return dt.date(m // 12, m % 12 + 1, 5)


SUMMARY = "select * from gold.loan_simulation_summary('house', %s::text[], %s::text[], %s, '', %s)"
NOTES = "select note from gold.loan_simulation_notes('house', %s::text[], %s::text[], %s, '', 'shorter')"


@pytest.mark.integration
def test_the_simulator_as_grafana_calls_it(settings, folder):
    write(folder, HOUSE.format(first_due=started(24)))
    loans.run(settings)
    with psycopg.connect(settings.dsn("admin"), autocommit=True) as conn:
        conn.execute("set role finance_grafana")  # gold only
        day = (dt.date.today() + dt.timedelta(days=400)).strftime("%d/%m/%Y")
        end, new_end, gained, interest, insurance, fees, net, early, inst = conn.execute(SUMMARY, (["30 000", ""], [day, ""], "", "shorter")).fetchone()
        assert new_end < end and gained > 0 and early == 30000 and fees == 450 and inst == Decimal("1109.20")
        assert insurance == gained * 30 and net == interest + insurance - fees > 0
        lower = conn.execute(SUMMARY, (["30 000", ""], [day, ""], "", "lower")).fetchone()
        assert lower[2] == 0 and lower[8] < Decimal("1109.20") and 0 < lower[3] < interest
        assert conn.execute(SUMMARY, (["", ""], ["", ""], "100", "shorter")).fetchone()[2] > 0
        nothing = conn.execute(SUMMARY, (["", ""], ["", ""], "", "shorter")).fetchone()
        assert nothing[2:8] == (0, 0, 0, 0, 0, 0)

        notes = lambda *a: " ".join(r[0] for r in conn.execute(NOTES, a))
        assert "Type an amount" in notes(["", ""], ["", ""], "")
        assert "minimum" in notes(["5000", ""], [day, ""], "") and "minimum" not in notes(["30000", ""], [day, ""], "")
        assert "in the past" in notes(["30000", ""], ["01/01/2020", ""], "")
        assert "More than what is still owed" in notes(["900000", ""], [day, ""], "")
        assert "raise the instalment" in notes(["", ""], ["", ""], "50")


@pytest.mark.integration
def test_terms_that_contradict_the_bank_are_refused_and_the_old_ones_stay(settings, folder):
    body = HOUSE.format(first_due=started(24))
    good = reference_schedule(200000, 3, "1109.20", 240)[11][3]
    write(folder, body + f"    checks: [{{after: 12, balance: {good}}}]\n")
    loans.run(settings)
    write(folder, body.replace("annual_rate: 3", "annual_rate: 3.1") + f"    checks: [{{after: 12, balance: {good}}}]\n")
    with pytest.raises(reference.ReferenceError, match="after instalment 12") as exc:
        loans.run(settings)
    assert "do not repay" in str(exc.value)
    assert q(settings, "select annual_rate from silver.loan") == [(3,)]


def statements(folder, amounts, until):
    """One operation per (months ago, amount), on a joint account whose listing ends on `until`."""
    rows = [row(f"{started(m):%d/%m/%Y}", f"{started(m):%d/%m/%Y}", ["Remboursement de prêt", "REF 1"], -a) for m, a in amounts]
    rows.append(row(f"{until:%d/%m/%Y}", f"{until:%d/%m/%Y}", ["Virement en votre faveur", "ALICE"], 1.0))
    (folder / "accounts.yaml").write_text('accounts:\n  - {alias: joint-current, bank: ca, last4: "1111", kind: current, person: joint, visibility: "group:finance"}\n')
    end = f"{until:%d/%m/%Y}"
    (folder / "a.csv").write_bytes(export(end, [account_block("Compte de Dépôt", "00011111111", 100.0, end, (f"{started(6):%d/%m/%Y}", end), rows)]))


STATEMENT = "    statement: {account: joint-current, label: 'remboursement de pr[eê]t'}\n"


@pytest.mark.integration
def test_instalments_are_checked_against_the_statements(settings, folder):
    write(folder, HOUSE.format(first_due=started(24)) + STATEMENT)
    # 4 months ago with the insurance included; the export ends on the last due day, before the debit shows up
    statements(folder, [(5, 1109.20), (4, 1139.20), (3, 1109.20)], started(2))
    bank.run(settings)
    loans.run(settings)
    status = dict(q(settings, "select due_date, statement_status from gold.loan_schedule"))
    assert [status[started(m)] for m in (5, 4, 3, 2, 1)] == ["seen"] * 3 + ["not_covered"] * 2


@pytest.mark.integration
def test_a_missing_or_different_instalment_fails_the_run_but_keeps_the_data(settings, folder):
    write(folder, HOUSE.format(first_due=started(24)) + STATEMENT)
    statements(folder, [(5, 1109.20), (3, 999.0)], started(2))
    bank.run(settings)
    with pytest.raises(NeedsAttention) as exc:
        loans.run(settings)
    assert f"{started(4)} (1109.20) is not in the statements" in str(exc.value) and "debited as 999.00" in str(exc.value)
    assert q(settings, "select count(*) from gold.loan_schedule") == [(240,)]


@pytest.mark.integration
def test_an_early_repayment_already_made_shortens_the_schedule(settings, folder):
    body = HOUSE.format(first_due=started(24))
    write(folder, body)
    loans.run(settings)
    write(folder, body + f"    early_repayments: [{{date: {started(10)}, amount: 40000}}]\n")
    loans.run(settings)  # the longer schedule's rows are gone, or the contract fails
    (n, extra), = q(settings, "select max(n), sum(extra) from gold.loan_schedule")
    assert n < 240 and extra == 40000
