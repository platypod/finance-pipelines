"""Business: the metric catalogue and the publisher (gold.business_measure, business_pending, business_split -> finance.business.*).

Monthly figures are historical samples (mid-month, immutable), published once their month is settled. The pending
figures and the forecast are a snapshot of *now*, so they are stamped with the time of the run.
"""

from __future__ import annotations

import datetime as dt
import logging
import time

from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest

from ...core.config import Settings
from ...core.publish_base import VIEWS, _Builder, _rows, _send, settled

log = logging.getLogger(__name__)

INVOICE_SETTLE_DAYS = 15  # an invoice can be dated a few days into the following month
INVOICE_MEASURES = {"invoiced_ht", "days_worked", "daily_rate"}
# measure -> (metric suffix, unit, has year-to-date and rolling views)
MEASURES: dict[str, tuple[str, str, bool]] = {
    "invoiced_ht": ("invoiced_eur", "EUR", True),
    "days_worked": ("days_worked", "d", True),
    "turnover_declared": ("turnover_declared_eur", "EUR", True),
    "urssaf_contributions": ("urssaf_contributions_eur", "EUR", True),
    "urssaf_cfp": ("urssaf_cfp_eur", "EUR", True),
    "income_tax_vl": ("income_tax_vl_eur", "EUR", True),
    "urssaf_total": ("urssaf_total_eur", "EUR", True),
    "net_after_charges": ("net_after_charges_eur", "EUR", True),
    "daily_rate": ("daily_rate_eur", "EUR", False),
    "effective_charge_rate": ("effective_charge_rate_percent", "%", False),
    "payment_lag": ("payment_lag_months", "1", False),
}
PENDING_METRICS = {  # gold.business_pending column -> (metric, unit)
    "pending_invoices": ("finance.business.pending_invoices", "1"),
    "pending_turnover": ("finance.business.pending_turnover_eur", "EUR"),
    "set_aside": ("finance.business.set_aside_eur", "EUR"),
    "next_payment": ("finance.business.next_payment_eur", "EUR"),
    "charge_rate": ("finance.business.charge_rate_percent", "%"),
}


def build_request(measures: list[dict], pending: list[dict], split: list[dict] = (), today: dt.date | None = None,
                  now_ns: int | None = None) -> tuple[ExportMetricsServiceRequest, int]:
    b = _Builder()
    for row in measures:
        measure = row["measure"]
        if measure not in MEASURES:
            raise ValueError(f"unknown measure {measure!r} in gold.business_measure")
        # settled() waits SETTLE_DAYS after the month; invoiced figures wait a bit longer.
        if measure in INVOICE_MEASURES:
            as_of = (today or dt.datetime.now(dt.timezone.utc).date()) - dt.timedelta(days=INVOICE_SETTLE_DAYS - 5)
            if not settled(row["period"], as_of):
                continue
        suffix, unit, views = MEASURES[measure]
        who = {"owner": row["owner"], "person": row["person"]}
        for prefix, column in VIEWS if views else VIEWS[:1]:
            b.add(f"finance.business.{prefix}{suffix}", unit, row["period"], row[column], **who)
    stamp = now_ns or time.time_ns()
    for row in pending:
        for column, (name, unit) in PENDING_METRICS.items():
            b.add_at(name, unit, stamp, row[column], owner=row["owner"], person=row["person"])
    # The split is re-estimated as documents arrive, so it cannot be a historical sample: a snapshot, the month as a label.
    for row in split:
        b.add_at("finance.business.split_eur", "EUR", stamp, row["amount"], owner=row["owner"], person=row["person"],
                 month=row["month"].isoformat()[:8] + "15", part=row["part"], vat=row["vat_mode"])
    return b.request, b.points


def publish_business(settings: Settings, *, timeout: float = 30.0) -> int:
    measures = _rows(settings, "select * from gold.business_measure order by period, measure, person")
    pending = _rows(settings, "select * from gold.business_pending order by entity")
    split = _rows(settings, "select * from gold.business_split order by entity, month, vat_mode, part")
    request, points = build_request(measures, pending, split)
    return _send(settings, request, points, "business", timeout)
