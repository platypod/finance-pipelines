"""Shared OTLP publishing machinery: build gauges from gold rows and push them to the gateway.

Each domain owns its metric catalogue (`domains/<name>/publish.py`) and uses this module to build and send.

Original notes, still true:

Publish gold figures (payslips, bank) as OTLP gauges so the *shared* Grafana can show them.

Postgres stays the source of truth. The published copy lives in the `finance` Mimir
tenant, where every series carries `owner=<login>`: the observability scope shim then
shows each person only their own series (the same mechanism Jellyfin uses). Admins see
all owners by design of that shim.

Facts that shape this module:
- One sample per payslip and view (month / year to date / rolling 12 months), stamped mid-month (the 15th, 12:00 UTC). Prometheus windows
  are left-open, so a sample exactly at a month boundary would fall out of
  `sum_over_time(x[$__range])` for calendar ranges; mid-month never does.
- Samples carry explicit historical timestamps, which the Python OTel SDK cannot emit,
  hence raw OTLP protobuf. The `finance` tenant accepts old samples (per-tenant Mimir
  limits); the gateway routes `finance.*` to that tenant and drops any finance series
  without a concrete owner.
- Mimir rejects a different value for an already-stored (series, timestamp), so a
  corrected historical figure cannot overwrite the old one: wipe the tenant and republish
  (see stack/src/finance/README.md). Re-publishing identical values is harmless.
- OTLP success means the gateway accepted the request, not that Mimir stored it.
"""

from __future__ import annotations

import datetime as dt
import logging
import time
from decimal import Decimal

import requests
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
    ExportMetricsServiceResponse,
)
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from opentelemetry.proto.resource.v1.resource_pb2 import Resource

from . import db
from .config import Settings

log = logging.getLogger(__name__)

VIEWS = (("", "value"), ("ytd_", "ytd_value"), ("r12_", "r12_value"))  # (name prefix, gold column)


def sample_time(period: dt.date) -> int:
    """Mid-month, 12:00 UTC, in nanoseconds."""
    ts = dt.datetime(period.year, period.month, 15, 12, tzinfo=dt.timezone.utc)
    return int(ts.timestamp()) * 1_000_000_000


def _kv(key: str, value: str) -> KeyValue:
    return KeyValue(key=key, value=AnyValue(string_value=value))


def _check_owner(owner: str) -> None:
    if not owner or owner.startswith("_"):
        raise ValueError(f"refusing to publish with owner={owner!r}: must be a login or group:<name>")


class _Builder:
    def __init__(self):
        self.request = ExportMetricsServiceRequest()
        rm = self.request.resource_metrics.add()
        rm.resource.CopyFrom(Resource(attributes=[_kv("service.name", "finance-payslips")]))
        self.scope = rm.scope_metrics.add()
        self.scope.scope.name = "platypod.finance"
        self.metrics: dict[str, object] = {}
        self.points = 0
        self.skipped_future = 0

    def add(self, name: str, unit: str, period: dt.date, value, *, owner: str, **attrs: str) -> None:
        """One monthly sample, stamped mid-month."""
        if value is None:
            return
        if sample_time(period) > time.time_ns() - 3600 * 10**9:
            # Mimir rejects a sample stamped in the future (err-mimir-too-far-in-future) and the gateway then drops the
            # whole request: a month whose mid-month stamp has not come yet is simply not published yet.
            _check_owner(owner)
            self.skipped_future += 1
            return
        self.add_at(name, unit, sample_time(period), value, owner=owner, **attrs)

    def add_at(self, name: str, unit: str, time_ns: int, value, *, owner: str, **attrs: str) -> None:
        if value is None:
            return
        _check_owner(owner)
        metric = self.metrics.get(name)
        if metric is None:
            metric = self.scope.metrics.add()
            metric.name, metric.unit = name, unit
            self.metrics[name] = metric
        dp = metric.gauge.data_points.add()
        dp.time_unix_nano = time_ns
        dp.as_double = float(value)
        dp.attributes.append(_kv("owner", owner))
        for k, v in attrs.items():
            dp.attributes.append(_kv(k, v))
        self.points += 1

SETTLE_DAYS = 5  # a month is published once it has been over for this long: card operations still land after month end


def settled(period: dt.date, today: dt.date | None = None) -> bool:
    """Samples are immutable in Mimir (a later, different value for the same timestamp is rejected), so a month is only
    published when it is complete and its late-booked operations have arrived."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    nxt = (period.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    return today >= nxt + dt.timedelta(days=SETTLE_DAYS)

def _rows(settings: Settings, sql: str) -> list[dict]:
    with db.connect(settings, "transform") as conn:
        cur = conn.execute(sql)
        names = [d.name for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]


def _send(settings: Settings, request: ExportMetricsServiceRequest, points: int, what: str, timeout: float) -> int:
    if not settings.otlp_endpoint:
        raise RuntimeError("OTEL_EXPORTER_OTLP_ENDPOINT is not set")
    url = settings.otlp_endpoint.rstrip("/") + "/v1/metrics"
    resp = requests.post(url, data=request.SerializeToString(), headers={"Content-Type": "application/x-protobuf"}, timeout=timeout)
    resp.raise_for_status()
    reply = ExportMetricsServiceResponse()
    reply.ParseFromString(resp.content)
    if reply.partial_success.rejected_data_points:
        raise RuntimeError(
            f"gateway rejected {reply.partial_success.rejected_data_points} of {points} data points: "
            f"{reply.partial_success.error_message}"
        )
    log.info("published %d %s data points (%d metrics)", points, what, len(request.resource_metrics[0].scope_metrics[0].metrics))
    return points
