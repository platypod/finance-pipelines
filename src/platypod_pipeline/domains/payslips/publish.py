"""Payslips: the metric catalogue and the publisher (gold.income_monthly + gold.payslip_measure -> finance.payslip.*)."""

from __future__ import annotations

import logging

from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest

from ...core.config import Settings
from ...core.publish_base import VIEWS, _Builder, _check_owner, _rows, _send

log = logging.getLogger(__name__)

# From gold.income_monthly: the ratios, the printed withholding rate and the leave balances. (Every flow
# figure comes from gold.payslip_measure below, in its three views.)
INCOME_METRICS: dict[str, tuple[str, str]] = {
    "finance.payslip.tax_rate_percent": ("%", "pas_rate"),
    "finance.payslip.net_to_gross_ratio": ("1", "net_to_gross"),
    "finance.payslip.contributions_to_gross_ratio": ("1", "contributions_to_gross"),
}
LEAVE_METRIC = "finance.payslip.leave_days"  # {kind="cp"|"rtt"}
LEAVE_COLUMNS = {"cp": "leave_cp_balance", "rtt": "leave_rtt_balance"}

# From gold.payslip_measure. One metric per measure and view, named
#   finance.payslip.[ytd_|r12_]<measure>_eur        (flows; pay_element{element}, contribution{category,side})
# so that a dashboard can switch Monthly / Year to date / Rolling 12 months by the metric-name prefix.
FLOW_MEASURES = (
    "gross", "net_before_tax", "net_paid", "tax_withheld", "taxable_net",
    "employee_contributions", "employer_contributions", "employer_cost",
)

def build_request(owner: str, income: list[dict], measures: list[dict]) -> tuple[ExportMetricsServiceRequest, int]:
    """Payslips. income: gold.income_monthly rows; measures: gold.payslip_measure rows.

    A payslip is personal: the series' owner (who may see it) and its person (whose it is, the dashboards'
    filter) are both the login of the person it belongs to.
    """
    _check_owner(owner)
    b = _Builder()
    who = {"owner": owner, "person": owner}
    for row in income:
        for name, (unit, column) in INCOME_METRICS.items():
            b.add(name, unit, row["period"], row[column], **who)
        for kind, column in LEAVE_COLUMNS.items():
            b.add(LEAVE_METRIC, "d", row["period"], row[column], kind=kind, **who)
    for row in measures:
        measure, item, side = row["measure"], row["item"], row["side"]
        if measure in FLOW_MEASURES:
            base, attrs = f"{measure}_eur", {}
        elif measure == "pay_element":
            base, attrs = "pay_element_eur", {"element": item}
        elif measure == "contribution":
            base, attrs = "contribution_eur", {"category": item, "side": side}
        else:
            raise ValueError(f"unknown measure {measure!r} in gold.payslip_measure")
        for prefix, column in VIEWS:
            b.add(f"finance.payslip.{prefix}{base}", "EUR", row["period"], row[column], **who, **attrs)
    return b.request, b.points

def publish_payslips(settings: Settings, *, timeout: float = 30.0) -> int:
    """Read the payslip gold tables, push to the gateway. Returns the number of data points sent."""
    if not settings.owner:
        raise RuntimeError("FINANCE_OWNER is not set")
    income = _rows(settings, "select * from gold.income_monthly order by period")
    measures = _rows(settings, "select * from gold.payslip_measure order by period, measure, item, side")
    request, points = build_request(settings.owner, income, measures)
    return _send(settings, request, points, f"payslip (owner {settings.owner})", timeout)


publish = publish_payslips  # historical name


publish = publish_payslips  # historical name
