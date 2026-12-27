"""Bank: the publisher (gold.bank_measure -> finance.bank.*). Only settled months are published."""

from __future__ import annotations

import datetime as dt
import logging

from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest

from ...core.config import Settings
from ...core.publish_base import VIEWS, _Builder, _rows, _send, settled

log = logging.getLogger(__name__)

def build_bank_request(measures: list[dict], today: dt.date | None = None) -> tuple[ExportMetricsServiceRequest, int]:
    """Bank. measures: gold.bank_measure rows. Each row carries its own owner (visibility) and person.
    Only settled months are published (see `settled`)."""
    b = _Builder()
    for row in measures:
        if not settled(row["period"], today):
            continue
        measure, who = row["measure"], {"owner": row["owner"], "person": row["person"]}
        if measure == "balance":
            b.add("finance.bank.balance_eur", "EUR", row["period"], row["value"], account=row["item1"], **who)
            continue
        if measure in ("spend", "income"):
            base, attrs = f"{measure}_eur", {"category": row["item1"], "subcategory": row["item2"]}
        elif measure == "spend_necessity":
            base, attrs = "spend_necessity_eur", {"necessity": row["item1"]}
        else:
            raise ValueError(f"unknown measure {measure!r} in gold.bank_measure")
        for prefix, column in VIEWS:
            b.add(f"finance.bank.{prefix}{base}", "EUR", row["period"], row[column], **who, **attrs)
    return b.request, b.points

def publish_bank(settings: Settings, *, timeout: float = 30.0) -> int:
    measures = _rows(settings, "select * from gold.bank_measure order by period, measure, person, item1, item2")
    request, points = build_bank_request(measures)
    return _send(settings, request, points, "bank", timeout)
