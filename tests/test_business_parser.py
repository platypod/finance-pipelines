import datetime as dt
from decimal import Decimal

import pytest
from business_fixtures import invoice, receipt, recap

from platypod_pipeline.core import publish_base as base
from platypod_pipeline.domains.business import publish
from platypod_pipeline.domains.business.parse import parse_text
from platypod_pipeline.domains.business.reference import ReferenceError, load_businesses


@pytest.mark.parametrize("v2,layout", [(False, "invoice_v1"), (True, "invoice_v2")])
def test_invoice_layouts(v2, layout):
    p = parse_text(invoice(v2=v2, days="2,5", amount="1 234,50"))
    assert (p.kind, p.layout, p.warnings) == ("invoice", layout, [])
    assert p.data == {"invoice_number": "2099001", "issue_date": "2099-01-31", "service_start": "2099-01-01",
                      "service_end": "2099-01-31", "days": "2.5", "amount_ht": "1234.50", "vat_rate": "0",
                      "amount_total": "1234.50", "client_name": "Acme", "client_order_ref": "PO-1"}


def test_invoice_that_does_not_add_up_is_flagged():
    assert parse_text(invoice(total="5 001,00")).warnings


@pytest.mark.parametrize("text,layout,period", [
    (recap(), "urssaf_recap", "2099-03-01"),
    (recap(old=True), "urssaf_recap", "2099-03-01"),
    (receipt(), "urssaf_receipt", "2099-04-01"),
])
def test_declaration_layouts(text, layout, period):
    p = parse_text(text)
    assert (p.kind, p.layout, p.warnings) == ("urssaf", layout, [])
    d = p.data
    assert (d["period"], d["turnover"], d["contributions"], d["cfp"], d["vl_tax"], d["total_due"], d["paid_amount"]) == (
        period, "5000", "1280", "10", "110", "1400", "1400")
    (line,) = d["lines"]
    assert line["activity"] == "bnc" and line["cfp"] == "10"
    assert [Decimal(line[k]) for k in ("contributions_rate", "cfp_rate", "vl_rate")] == [Decimal("25.6"), Decimal("0.2"), Decimal("2.2")]


@pytest.mark.parametrize("text", [recap(total="1 401"), recap(paid="1 300"), receipt(contributions="999", total="1 119")])
def test_declaration_arithmetic_is_checked(text):
    assert parse_text(text).warnings


def test_unknown_document():
    assert parse_text("Attestation de vigilance") is None


def test_business_yaml_is_validated(tmp_path):
    (tmp_path / "business.yaml").write_text("businesses:\n- {alias: a, person: Bob, visibility: a, folder: ../x}\n")
    with pytest.raises(ReferenceError) as exc:
        load_businesses(tmp_path / "business.yaml")
    assert "person" in str(exc.value) and "folder" in str(exc.value)


def measure(period, name, value="10"):
    return {"period": period, "measure": name, "person": "alex", "owner": "alex", "value": Decimal(value),
            "ytd_value": Decimal(value), "r12_value": None}


def metrics(request):
    return {m.name: [(p.time_unix_nano, p.as_double) for p in m.gauge.data_points]
            for m in request.resource_metrics[0].scope_metrics[0].metrics}


def test_publisher_views_settlement_and_snapshot():
    jan = dt.date(2026, 1, 1)
    rows = [measure(jan, "invoiced_ht"), measure(jan, "turnover_declared"), measure(jan, "daily_rate")]
    pending = [{"owner": "alex", "person": "alex", "pending_invoices": 2, "pending_turnover": Decimal("100"),
                "set_aside": Decimal("28"), "next_payment": Decimal("14"), "charge_rate": None}]
    early = metrics(publish.build_request(rows, pending, today=dt.date(2026, 2, 10), now_ns=123)[0])
    assert "finance.business.invoiced_eur" not in early and "finance.business.daily_rate_eur" not in early  # 15 days
    assert {"finance.business.turnover_declared_eur", "finance.business.ytd_turnover_declared_eur"} <= early.keys()
    late = metrics(publish.build_request(rows, pending, today=dt.date(2026, 2, 16), now_ns=123)[0])
    assert late["finance.business.invoiced_eur"] == [(base.sample_time(jan), 10.0)]
    assert "finance.business.ytd_daily_rate_eur" not in late  # a ratio has no year-to-date
    assert late["finance.business.set_aside_eur"] == [(123, 28.0)]
    assert "finance.business.charge_rate_percent" not in late


def test_unknown_measure_is_refused():
    with pytest.raises(ValueError):
        publish.build_request([measure(dt.date(2026, 1, 1), "mystery")], [])
