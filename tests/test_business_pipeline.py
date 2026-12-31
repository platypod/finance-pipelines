"""Business pipeline end to end on INVENTED documents: the PDF reader is stubbed to return fixture text."""

from decimal import Decimal

import pytest
from business_fixtures import invoice, receipt, recap

from platypod_pipeline.core import db
from platypod_pipeline.core.config import Settings
from platypod_pipeline.core.ingest import NeedsAttention
from platypod_pipeline.core.migrate import migrate
from platypod_pipeline.domains.business import pipeline as business

pytestmark = pytest.mark.integration


@pytest.fixture
def settings():
    s = Settings()
    migrate(s)

    def wipe():
        with db.connect(s, "admin") as conn:
            for table in ("gold.business_measure", "gold.business_pending", "gold.business_split",
                      "silver.business_tax_setting", "silver.invoice_declaration_match",
                          "silver.urssaf_declaration_line", "silver.urssaf_declaration", "silver.invoice",
                          "silver.business_entity", "bronze.business_document"):
                conn.execute(f"delete from {table}")

    wipe()
    yield s
    wipe()


# Invoiced Jan, Feb (same amount) and Mar; declared, on a cash basis, two months later: Mar, Apr. March is pending.
DOCS = {
    "inv/a.pdf": invoice("2099001"),
    "inv/b.pdf": invoice("2099002", "28/02/2099", "01/02/2099", "28/02/2099", v2=True),
    "inv/c.pdf": invoice("2099003", "31/03/2099", "01/03/2099", "31/03/2099", days="4", amount="2 000,00"),
    "urssaf/misnamed.pdf": recap("mars 2099"),
    "urssaf/other.pdf": receipt("Avril 2099"),
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name, text in DOCS.items():
        path = tmp_path / "alex" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (tmp_path / "alex" / "inv" / "._a.pdf").write_text("AppleDouble debris")
    (tmp_path / "business.yaml").write_text(
        "businesses:\n- {alias: alex-freelance, person: alex, visibility: alex, folder: alex}\n")
    monkeypatch.setenv("BUSINESS_DIR", str(tmp_path))
    monkeypatch.setattr(business, "read_text", lambda path: path.read_text())
    return tmp_path / "alex"


def q(settings, sql, *args):
    with db.connect(settings) as conn:
        return conn.execute(sql, args).fetchall()


def test_end_to_end_match_pending_and_rerun(settings, folder):
    business.run(settings)
    business.run(settings)  # nothing new: models and contracts still pass

    matches = q(settings, "select invoice_number, to_char(declaration_period, 'YYYY-MM'), lag_months"
                          " from silver.invoice_declaration_match order by 1")
    assert matches == [("2099001", "2099-03", 2), ("2099002", "2099-04", 2)]
    assert q(settings, "select pending_invoices, pending_turnover, charge_rate, set_aside, to_char(next_period, 'YYYY-MM'),"
                       " next_payment from gold.business_pending") == [
        (1, Decimal("2000.00"), Decimal("28.000"), Decimal("560.00"), "2099-05", Decimal("560.00"))]
    got = {(m, p): (v, y) for m, p, v, y in q(
        settings, "select measure, to_char(period, 'MM'), value, ytd_value from gold.business_measure")}
    assert got[("invoiced_ht", "02")] == (Decimal("5000.00"), Decimal("10000.00"))
    assert got[("urssaf_total", "04")] == (Decimal("1400.00"), Decimal("2800.00"))
    assert got[("net_after_charges", "03")][0] == Decimal("3600.00")
    assert got[("daily_rate", "03")] == (Decimal("500.00"), None)
    assert ("turnover_declared", "01") not in got  # no declaration = unknown, not zero
    assert q(settings, "select count(*), count(*) filter (where status = 'parsed') from bronze.business_document") == [(5, 5)]


def test_bad_documents_fail_the_run_after_loading_the_rest(settings, folder):
    (folder / "inv" / "wrong.pdf").write_text(invoice("2099005", total="1,00"))   # review, and leaves 004 missing
    (folder / "inv" / "d.pdf").write_text(invoice("2099006"))                     # fine, but 004 and 005 are gaps
    (folder / "urssaf" / "note.pdf").write_text("Attestation de vigilance")
    with pytest.raises(NeedsAttention) as exc:
        business.run(settings)
    message = str(exc.value)
    assert "inv/wrong.pdf" in message and "urssaf/note.pdf" in message
    assert "invoice no. 4 of 2099 is missing" in message and "invoice no. 5 of 2099" in message
    assert q(settings, "select count(*) from silver.invoice") == [(4,)]
    (status,) = q(settings, "select status from ops.pipeline_run where job = %s order by started_at desc limit 1", business.JOB)[0]
    assert status == "failed"


SPLIT_SQL = ("select part, sum(amount) from gold.business_split where vat_mode = %s group by part")


def test_split_without_vat_adds_up_to_what_was_billed(settings, folder):
    business.run(settings)
    got = dict(q(settings, SPLIT_SQL, "included"))
    assert got == dict(q(settings, SPLIT_SQL, "on_top"))  # under the VAT threshold: no difference
    assert got["vat_due"] == 0
    assert sum(v for k, v in got.items() if k != "received") == Decimal("12000.00")
    assert got["received"] == Decimal("10000.00")
    assert (got["urssaf_paid"] > 0, got["urssaf_due"]) == (True, Decimal("516.00"))  # pending March at 25.8 %
    # 12 000 x 66 % stays in the 0 % bracket: what was paid as versement liberatoire is owed back
    assert got["income_tax_due"] == -got["income_tax_paid"]


def test_split_with_vat_and_other_income(settings, folder):
    (folder.parent / "business.yaml").write_text(
        "businesses:\n- {alias: alex-freelance, person: alex, visibility: alex, folder: alex,\n"
        "   vat_since: 2099-02-01, other_income: 50000}\n")
    business.run(settings)
    included, on_top = (dict(q(settings, SPLIT_SQL, mode)) for mode in ("included", "on_top"))
    assert included["vat_due"] == Decimal("1166.66")  # 5 000 and 2 000 of work from February, VAT inside, rounded per invoice
    assert on_top["vat_due"] == Decimal("1400.00")
    assert sum(v for k, v in included.items() if k != "received") == Decimal("12000.00")
    assert sum(v for k, v in on_top.items() if k != "received") == Decimal("13400.00")
    # other income puts every business euro in the 30 % bracket: 30 % of 66 % of the receipts
    total = on_top["income_tax_paid"] + on_top["income_tax_due"]
    assert abs(total - Decimal("2376.00")) <= Decimal("0.05")
