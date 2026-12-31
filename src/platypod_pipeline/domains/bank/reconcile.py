"""Do the balances printed on successive exports agree with the operations in between?

A balance is a snapshot of the moment the file was downloaded: it holds the operations of that day booked so far, and
nobody knows which. So a balance is compatible with every subset of its day's operations, and two balances agree when
some subset explains the difference. A mismatch means a missing or duplicated row: worth an alert, never a reason to
refuse the import.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from ...core import db
from ...core.config import Settings

MAX_OPS = 16  # beyond this many operations on the download day, nearly any difference has an explanation

BALANCES_SQL = """
    select b.account, b.as_of, b.balance
    from silver.bank_balance b
    where b.as_of <= (select max(to_date(e ->> 'period_to', 'DD/MM/YYYY'))
                      from bronze.bank_file f cross join lateral jsonb_array_elements(f.accounts) e
                      join silver.bank_account a on a.bank = f.bank and a.last4 = e ->> 'last4'
                      where f.status = 'parsed' and e ->> 'period_to' <> '' and a.alias = b.account)
    order by 1, 2
"""


def _levels(balance: Decimal, before: Decimal, day: list[Decimal]) -> set[Decimal]:
    """The possible balances with no operation at all counted: one per subset of the day's operations."""
    sums = {Decimal(0)}
    for amount in day:
        sums |= {s + amount for s in sums}
    return {balance - before - s for s in sums}


def mismatches(balances: list[tuple[str, date, Decimal]], operations: list[tuple[str, date, Decimal]]) -> list[str]:
    """balances: only those whose day is fully listed by some export."""
    ops: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    for account, day, amount in operations:
        ops[account].append((day, amount))
    out: list[str] = []
    previous: dict[str, tuple[date, set[Decimal]]] = {}
    for account, as_of, balance in sorted(balances):
        today = [a for d, a in ops[account] if d == as_of]
        if len(today) > MAX_OPS:
            continue
        levels = _levels(balance, sum((a for d, a in ops[account] if d < as_of), Decimal(0)), today)
        if account in previous:
            since, known = previous[account]
            if common := levels & known:
                levels = common
            else:
                gap = min((a - b for a in levels for b in known), key=abs)
                out.append(f"{account}: between the balances of {since} and {as_of}, at least {gap:+} is not explained by the operations "
                           "(a missing or duplicated row?)")
        previous[account] = (as_of, levels)
    return out


def check(settings: Settings) -> list[str]:
    with db.connect(settings, "transform") as conn:
        return mismatches(conn.execute(BALANCES_SQL).fetchall(),
                          conn.execute("select account, booking_date, amount from silver.bank_transaction").fetchall())
