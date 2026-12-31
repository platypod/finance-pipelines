"""The private description of the loans, copied by hand from the loan papers (never in this public repo):

    <LOANS_DIR>/loans.yaml
    loans:
      - alias: car                  # key, lower case
        label: Car loan             # shown in the dashboard
        person: joint               # a login, or joint
        visibility: group:finance   # a login or group:<name>
        principal: 10000
        annual_rate: 4.2            # percent, without insurance
        months: 48
        instalment: 226.70          # without insurance
        first_due: 2030-02-05
        # optional
        insurance: 5.10             # per month, everyone insured
        upfront_fees: 0             # paid once at the start
        first_extra_interest: 0     # added to the first instalment
        fee_rule: consumer          # early-repayment fee: mortgage | consumer | none (default)
        min_early_repayment_pct: 0  # smallest early repayment allowed, percent of the principal
        statement: {account: joint-current, label: 'pret auto'}   # find the instalments in the bank statements
        checks: [{after: 12, balance: 7687.55}]                   # balances printed by the bank, compared to the cent
        early_repayments: [{date: 2031-03-01, amount: 1000, effect: shorter}]   # already made; shorter | lower
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg
import yaml

from ...core import db
from ...core.config import Settings
from ...core.ingest import LOGIN, VISIBILITY

FEE_RULES = {"mortgage", "consumer", "none"}
EFFECTS = {"shorter", "lower"}
REQUIRED = {"alias", "label", "person", "visibility", "principal", "annual_rate", "months", "instalment", "first_due"}
OPTIONAL = {"insurance", "upfront_fees", "first_extra_interest", "fee_rule", "min_early_repayment_pct", "statement", "checks",
            "early_repayments"}


class ReferenceError(ValueError):
    """Invalid loans.yaml; the message lists every problem found."""


def _number(value, where: str, errors: list[str], *, positive: bool = False) -> Decimal:
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or (positive and n == 0):
            raise InvalidOperation
        return n
    except InvalidOperation:
        errors.append(f"{where} must be a {'positive ' if positive else ''}number, got {value!r}")
        return Decimal(0)


def _date(value, where: str, errors: list[str]) -> date | None:
    if isinstance(value, date):
        return value
    errors.append(f"{where} must be a date like 2030-01-31, got {value!r}")
    return None


def _loan(raw: dict, where: str, errors: list[str]) -> dict:
    if missing := sorted(k for k in REQUIRED if raw.get(k) in (None, "")):
        errors.append(f"{where}: missing {', '.join(missing)}")
        return {}
    if unknown := sorted(set(raw) - REQUIRED - OPTIONAL):
        errors.append(f"{where}: unknown keys {', '.join(unknown)}")
    out = {k: str(raw[k]).strip() for k in ("alias", "label", "person", "visibility")}
    if not LOGIN.match(out["alias"]):
        errors.append(f"{where}: alias {out['alias']!r} must be a lower-case name")
    if not LOGIN.match(out["person"]):
        errors.append(f"{where}: person {out['person']!r} must be a lower-case login (or 'joint')")
    if not VISIBILITY.match(out["visibility"]):
        errors.append(f"{where}: visibility must be a login or group:<name>, got {out['visibility']!r}")
    for key in ("principal", "instalment"):
        out[key] = _number(raw[key], f"{where}: {key}", errors, positive=True)
    for key in ("annual_rate", "insurance", "upfront_fees", "first_extra_interest", "min_early_repayment_pct"):
        out[key] = _number(raw.get(key) or 0, f"{where}: {key}", errors)
    out["months"] = raw["months"]
    if not isinstance(raw["months"], int) or not 1 <= raw["months"] <= 600:
        errors.append(f"{where}: months must be a whole number from 1 to 600, got {raw['months']!r}")
    out["first_due"] = _date(raw["first_due"], f"{where}: first_due", errors)
    out["fee_rule"] = raw.get("fee_rule") or "none"
    if out["fee_rule"] not in FEE_RULES:
        errors.append(f"{where}: fee_rule must be one of {', '.join(sorted(FEE_RULES))}, got {out['fee_rule']!r}")
    statement = raw.get("statement") or {}
    out["statement_account"], out["statement_label"] = statement.get("account"), statement.get("label")
    if statement and not out["statement_label"]:
        errors.append(f"{where}: statement needs a label")
    out["checks"] = [(c.get("after"), _number(c.get("balance"), f"{where}: checks balance", errors)) for c in raw.get("checks") or []]
    out["early_repayments"] = []
    for e in raw.get("early_repayments") or []:
        day = _date(e.get("date"), f"{where}: early_repayments date", errors)
        amount = _number(e.get("amount"), f"{where}: early_repayments amount", errors, positive=True)
        effect = e.get("effect") or "shorter"
        if effect not in EFFECTS:
            errors.append(f"{where}: early_repayments effect must be shorter or lower, got {effect!r}")
        out["early_repayments"].append({"date": str(day), "amount": float(amount), "effect": effect})
    return out


def load_loans(path: Path) -> list[dict]:
    if not path.exists():
        raise ReferenceError(f"{path.name} is missing: it holds the terms of each loan")
    doc = yaml.safe_load(path.read_text()) or {}
    errors: list[str] = []
    loans = [_loan(raw, f"loans[{i}] {raw.get('alias', '')}".strip(), errors) for i, raw in enumerate(doc.get("loans") or [], 1)]
    aliases = [loan.get("alias") for loan in loans if loan]
    if len(aliases) != len(set(aliases)):
        errors.append("two loans have the same alias")
    if not loans:
        errors.append("no loan declared")
    if errors:
        raise ReferenceError(f"{path.name}:\n  " + "\n  ".join(errors))
    return loans


def write_reference(settings: Settings, loans: list[dict]) -> None:
    """Replace silver.loan, in one transaction with the checks: terms that do not reproduce the bank's own figures are
    refused, and the previous ones stay."""
    columns = ["loan", "label", "person", "visibility", "principal", "annual_rate", "months", "instalment", "insurance",
               "upfront_fees", "first_due", "first_extra_interest", "fee_rule", "min_early_repayment_pct", "early_repayments",
               "statement_account", "statement_label"]
    problems: list[str] = []
    with db.connect(settings, "transform", autocommit=False) as conn:
        for loan in loans:
            if loan["statement_label"]:
                try:
                    with conn.transaction():
                        conn.execute("select '' ~* %s", (loan["statement_label"],))
                except psycopg.Error as exc:
                    problems.append(f"{loan['alias']}: invalid statement label: {str(exc).splitlines()[0]}")
        conn.execute("delete from silver.loan")
        for loan in loans:
            row = {**loan, "loan": loan["alias"], "early_repayments": json.dumps(loan["early_repayments"])}
            conn.execute(f"insert into silver.loan ({', '.join(columns)}) values ({', '.join(f'%({c})s' for c in columns)})", row)
            # the bank's original table: before any early repayment
            plan = {n: (closing, instalment) for n, closing, instalment in conn.execute(
                "select p.n, p.closing, p.instalment from silver.loan l cross join lateral gold.loan_plan(l.principal, l.annual_rate,"
                " l.instalment, l.months, l.first_due) p where l.loan = %s", (loan["alias"],))}
            for after, balance in loan["checks"]:
                got = plan.get(after, (None,))[0]
                if got != balance:
                    problems.append(f"{loan['alias']}: after instalment {after} the bank prints {balance}, these terms give {got}")
            # rounding only moves the last instalment by cents, up to a few euros on a long loan
            last = plan[max(plan)][1]
            if max(plan) != loan["months"] or last > loan["instalment"] + 5:
                problems.append(f"{loan['alias']}: {loan['months']} instalments of {loan['instalment']} do not repay {loan['principal']}"
                                f" at {loan['annual_rate']} % (ends after {max(plan)}, last one {last})")
        if problems:
            conn.rollback()
            raise ReferenceError("loans.yaml:\n  " + "\n  ".join(problems))
        conn.commit()
