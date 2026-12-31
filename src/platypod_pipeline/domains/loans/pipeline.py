"""Loans: the private loans.yaml -> silver.loan -> gold.loan + gold.loan_schedule, matched with the bank statements.

    LOANS_DIR   directory of loans.yaml (read-only mount)   [/data/loans]

The PDFs are never read: the terms are typed once and proven against balances printed by the bank (`checks`).
Nothing is published to Mimir, which refuses future dates: the dashboard reads Postgres. Run after the bank pipeline.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from ...core import db
from ...core.config import Settings
from ...core.dbt import run_dbt
from ...core.ingest import NeedsAttention
from ...core.lineage import Dataset
from ...core.runner import pipeline_run
from . import reference

log = logging.getLogger(__name__)
JOB = "finance.loans"
OUTPUTS = ["silver.loan", "gold.loan", "gold.loan_schedule"]
MODELS = "loan loan_schedule"

PROBLEMS_SQL = """
    select loan || ': the instalment of ' || due_date || ' (' || instalment || ') '
           || case statement_status when 'missing' then 'is not in the statements'
                                    else 'was debited as ' || statement_amount end
    from gold.loan_schedule where statement_status in ('missing', 'different') order by loan, n
"""


def run(settings: Settings | None = None) -> None:
    settings = settings or Settings()
    root = Path(os.environ.get("LOANS_DIR", "/data/loans"))
    inputs = [Dataset(str(root), namespace=os.environ.get("LOANS_NAMESPACE", "file://loans")),
              Dataset("silver.bank_transaction", "silver.bank_transaction")]
    with pipeline_run(JOB, inputs=inputs, outputs=[Dataset(n, n) for n in OUTPUTS], settings=settings) as run:
        with run.step("reference"):
            loans = reference.load_loans(root / "loans.yaml")
            reference.write_reference(settings, loans)
            run.add_rows("silver.loan", len(loans))
        with run.step("transform"):
            run_dbt(run, "build", select=MODELS)
            with db.connect(settings, "transform") as conn:
                for table in OUTPUTS[1:]:
                    run.rows[table] = conn.execute(f"select count(*) from {table}").fetchone()[0]
        with run.step("contract"):
            for ds in OUTPUTS:
                run.check_contract(ds)
        with db.connect(settings, "transform") as conn:
            problems = [r[0] for r in conn.execute(PROBLEMS_SQL)]
        if problems:
            raise NeedsAttention("; ".join(problems) + ". An early repayment or a changed instalment? Declare it in loans.yaml.")
