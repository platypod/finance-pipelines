import datetime as dt
from decimal import Decimal

import pytest

from platypod_pipeline.core import publish_base as base
from platypod_pipeline.domains.bank import publish as pbk
from platypod_pipeline.domains.payslips import publish as pps


def income_row(period, **kw):
    row = {c: None for _, c in pps.INCOME_METRICS.values()} | {"leave_cp_balance": None, "leave_rtt_balance": None}
    row.update(period=period, net_to_gross=Decimal("0.7"), **kw)
    return row


def measure(period, name, value, ytd=None, r12=None, item="", side=""):
    return {"period": period, "measure": name, "item": item, "side": side, "value": value, "ytd_value": ytd, "r12_value": r12}


def points(req):
    out = {}
    for m in req.resource_metrics[0].scope_metrics[0].metrics:
        out[m.name] = [(dp.time_unix_nano, dp.as_double, {a.key: a.value.string_value for a in dp.attributes}) for dp in m.gauge.data_points]
    return out


def test_samples_are_mid_month_utc_so_calendar_ranges_never_miss_them():
    ns = base.sample_time(dt.date(2020, 2, 1))
    assert dt.datetime.fromtimestamp(ns / 1e9, dt.timezone.utc) == dt.datetime(2020, 2, 15, 12, tzinfo=dt.timezone.utc)


def test_every_point_carries_the_owner_and_nulls_are_skipped():
    jan, feb = dt.date(2026, 1, 1), dt.date(2026, 2, 1)
    req, n = pps.build_request(
        "alice",
        [income_row(jan), income_row(feb, leave_rtt_balance=Decimal("4.5"))],
        [
            measure(jan, "gross", Decimal("5000"), ytd=Decimal("5000"), r12=None),
            measure(feb, "gross", Decimal("5100"), ytd=Decimal("10100"), r12=None),
            measure(jan, "employer_cost", None),  # not printed: no point in any view
        ],
    )
    got = points(req)
    assert all(attrs["owner"] == "alice" and attrs["person"] == "alice" for series in got.values() for _, _, attrs in series)
    assert [v for _, v, _ in got["finance.payslip.gross_eur"]] == [5000.0, 5100.0]
    assert [v for _, v, _ in got["finance.payslip.ytd_gross_eur"]] == [5000.0, 10100.0]
    assert "finance.payslip.r12_gross_eur" not in got  # NULL until 12 months exist
    assert not any("employer_cost" in name for name in got)
    assert got["finance.payslip.leave_days"] == [(base.sample_time(feb), 4.5, {"owner": "alice", "person": "alice", "kind": "rtt"})]
    assert n == sum(len(v) for v in got.values())


def test_pay_elements_and_contributions_are_published_in_every_view_zeros_included():
    jan = dt.date(2026, 1, 1)
    req, _ = pps.build_request(
        "alice",
        [],
        [
            measure(jan, "pay_element", Decimal("0"), ytd=Decimal("0"), r12=Decimal("1200"), item="bonus"),
            measure(jan, "contribution", Decimal("0"), ytd=Decimal("25"), item="health", side="employee"),
        ],
    )
    got = points(req)
    # a zero is a real sample: without it a carried-forward series would show last month's amount
    assert got["finance.payslip.pay_element_eur"] == [(base.sample_time(jan), 0.0, {"owner": "alice", "person": "alice", "element": "bonus"})]
    assert got["finance.payslip.r12_pay_element_eur"][0][1] == 1200.0
    assert got["finance.payslip.ytd_contribution_eur"] == [(base.sample_time(jan), 25.0, {"owner": "alice", "person": "alice", "category": "health", "side": "employee"})]


@pytest.mark.parametrize("owner", ["", "_shared", "_admin"])
def test_refuses_to_publish_without_a_real_owner(owner):
    with pytest.raises(ValueError):
        pps.build_request(owner, [income_row(dt.date(2026, 1, 1))], [])


def test_unknown_measure_is_an_error_not_a_silent_drop():
    with pytest.raises(ValueError):
        pps.build_request("alice", [], [measure(dt.date(2026, 1, 1), "mystery", Decimal("1"))])


def test_metric_catalog_matches_the_gold_contracts():
    import yaml
    from pathlib import Path

    def columns(name):
        c = yaml.safe_load((Path(__file__).parents[1] / "contracts" / f"{name}.odcs.yaml").read_text())
        return {p["name"] for p in c["schema"][0]["properties"]}

    assert {c for _, c in pps.INCOME_METRICS.values()} | set(pps.LEAVE_COLUMNS.values()) <= columns("gold.income_monthly")
    assert {c for _, c in base.VIEWS} | {"period", "measure", "item", "side"} <= columns("gold.payslip_measure")


def bank_row(period, measure, person, owner, item1="", item2="", value=None, ytd=None, r12=None):
    return {"period": period, "measure": measure, "person": person, "owner": owner, "item1": item1, "item2": item2,
            "value": value, "ytd_value": ytd, "r12_value": r12}


def test_bank_series_carry_their_own_owner_and_person():
    jan = dt.date(2026, 1, 1)
    req, n = pbk.build_bank_request([
        bank_row(jan, "spend", "alice", "group:finance", "food", "groceries", Decimal("300"), Decimal("300")),
        bank_row(jan, "spend", "joint", "group:finance", "home", "utilities", Decimal("80"), Decimal("80"), Decimal("960")),
        bank_row(jan, "spend_necessity", "alice", "alice", "luxury", "", Decimal("50"), Decimal("50")),
        bank_row(jan, "balance", "alice", "alice", "ca-alice-current", "", Decimal("1500")),
        bank_row(jan, "income", "alice", "group:finance", "income", "salary", Decimal("3500"), Decimal("3500")),
    ])
    got = points(req)
    assert got["finance.bank.spend_eur"][0][2] == {"owner": "group:finance", "person": "alice", "category": "food", "subcategory": "groceries"}
    assert got["finance.bank.spend_eur"][1][2]["person"] == "joint"
    assert got["finance.bank.r12_spend_eur"][0][1] == 960.0 and len(got["finance.bank.r12_spend_eur"]) == 1  # NULL r12 skipped
    assert got["finance.bank.spend_necessity_eur"][0][2] == {"owner": "alice", "person": "alice", "necessity": "luxury"}
    assert got["finance.bank.balance_eur"] == [(base.sample_time(jan), 1500.0, {"owner": "alice", "person": "alice", "account": "ca-alice-current"})]
    assert "finance.bank.ytd_balance_eur" not in got  # a balance is a stock, not a flow: one view only
    assert n == sum(len(v) for v in got.values())


@pytest.mark.parametrize("owner", ["", "_shared", "_admin"])
def test_bank_publication_refuses_a_non_concrete_owner(owner):
    with pytest.raises(ValueError):
        pbk.build_bank_request([bank_row(dt.date(2026, 1, 1), "spend", "alice", owner, "food", "groceries", Decimal("1"))])


def test_no_label_or_merchant_can_reach_the_metrics():
    """Row-level data stays in Postgres: the bank request is built from gold aggregates only."""
    import inspect

    src = inspect.getsource(pbk.build_bank_request)
    assert "label" not in src.replace("label_", "") and "merchant" not in src


def test_a_month_is_published_only_once_it_has_settled():
    d = dt.date
    assert not base.settled(d(2026, 9, 1), d(2026, 10, 5))   # over, but late card operations may still land
    assert base.settled(d(2026, 9, 1), d(2026, 10, 6))
    assert not base.settled(d(2026, 10, 1), d(2026, 10, 20))  # the running month never is
    assert base.settled(d(2025, 12, 1), d(2026, 1, 6))        # year boundary
    rows = [bank_row(d(2026, 8, 1), "spend", "alice", "alice", "food", "groceries", Decimal("5")),
            bank_row(d(2026, 9, 1), "spend", "alice", "alice", "food", "groceries", Decimal("7"))]
    _, n_early = pbk.build_bank_request(rows, today=d(2026, 10, 3))
    _, n_late = pbk.build_bank_request(rows, today=d(2026, 10, 9))
    assert n_late == 2 * n_early  # August only, then August and September


def test_a_future_stamped_sample_is_skipped_instead_of_getting_the_whole_batch_rejected():
    b = base._Builder()
    b.add("finance.x", "EUR", dt.date(2999, 1, 1), 1, owner="alice")
    b.add("finance.x", "EUR", dt.date(2026, 1, 1), 1, owner="alice")
    assert (b.points, b.skipped_future) == (1, 1)
