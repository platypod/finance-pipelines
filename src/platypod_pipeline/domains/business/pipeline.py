"""Micro-entrepreneur: invoice and URSSAF declaration PDFs -> bronze -> silver/gold (dbt) -> contract gate -> publish.

    BUSINESS_DIR       business.yaml + one folder of PDFs per business (read-only mount)   [/data/business]
    BUSINESS_REPARSE   "1" re-parses files whose stored parser_version is older

Files are keyed by business + SHA-256, so re-running is a no-op until a new document shows up. What a document is
(invoice, declaration) and which month it covers come from its content, never from its file name.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from ...core import db
from ...core.config import Settings
from ...core.dbt import run_dbt
from ...core.ingest import NeedsAttention, sha256
from ...core.lineage import Dataset
from ...core.runner import RunContext, pipeline_run
from . import PARSER_VERSION, reference
from .parse import parse_text, read_text
from .publish import publish_business

log = logging.getLogger(__name__)
JOB = "finance.business"
MODELS = "invoice urssaf_declaration urssaf_declaration_line invoice_declaration_match business_measure business_pending business_split"
OUTPUTS = ["bronze.business_document", "silver.business_entity", "silver.business_tax_setting", "silver.invoice", "silver.urssaf_declaration",
           "silver.urssaf_declaration_line", "silver.invoice_declaration_match", "gold.business_measure", "gold.business_pending",
           "gold.business_split"]

# Problems that must not block what is good, but must not stay silent either: the run fails after publishing.
UNRESOLVED_SQL = """
    select source_path || ' (' || status || '): ' || left(coalesce(warnings ->> 0, ''), 120)
    from bronze.business_document d
    where status <> 'parsed'
      and not exists (select 1 from silver.invoice i where i.entity = d.entity and i.invoice_number = d.data ->> 'invoice_number')
      and not exists (select 1 from silver.urssaf_declaration u where u.entity = d.entity and u.period::text = d.data ->> 'period')
    order by source_path
"""
GAPS_SQL = """
    select entity || ': invoice no. ' || n || ' of ' || y || ' is missing'
    from (select entity, left(invoice_number, 4) as y, min(sequence) as lo, max(sequence) as hi from silver.invoice group by 1, 2) r
    cross join lateral generate_series(lo, hi) n
    where not exists (select 1 from silver.invoice i where i.entity = r.entity and left(i.invoice_number, 4) = r.y and i.sequence = n)
    order by 1
"""
ORPHANS_SQL = """
    select entity || ': the declaration of ' || to_char(period, 'YYYY-MM') || ' matches no invoice'
    from silver.urssaf_declaration d
    where turnover > 0 and not exists
      (select 1 from silver.invoice_declaration_match m where m.entity = d.entity and m.declaration_period = d.period)
    order by 1
"""


def discover(folder: Path) -> list[Path]:
    """Every PDF of a business, skipping macOS `._*` and Synology `@eaDir` debris."""
    return sorted(p for p in folder.rglob("*")
                  if p.is_file() and p.suffix.lower() == ".pdf" and not p.name.startswith("._") and "@eaDir" not in p.parts)


def load_file(settings: Settings, ctx: RunContext, root: Path, entity: str, path: Path, digest: str) -> str:
    """Parse one PDF and write it to bronze in one transaction; returns its status."""
    stat = path.stat()
    try:
        parsed = parse_text(read_text(path))
    except Exception as exc:  # a corrupt PDF must not stop the other documents
        parsed, failure = None, f"unreadable: {type(exc).__name__}"
    else:
        failure = "no known layout"
    if parsed is None:
        kind, layout, status, warnings, data = "unknown", "unknown", "unsupported", [failure], {}
    else:
        kind, layout, warnings, data = parsed.kind, parsed.layout, parsed.warnings, parsed.data
        status = "parsed" if not warnings else "review"
    with db.connect(settings, "ingest", autocommit=False) as conn:
        conn.execute("delete from bronze.business_document where entity = %s and sha256 = %s", (entity, digest))
        conn.execute(
            "insert into bronze.business_document (entity, sha256, kind, source_path, size_bytes, file_mtime, layout,"
            " parser_version, status, warnings, data, _run_id, _ingested_at)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, now())",
            (entity, digest, kind, str(path.relative_to(root)), stat.st_size, datetime.fromtimestamp(stat.st_mtime, timezone.utc),
             layout, PARSER_VERSION, status, json.dumps(warnings), json.dumps(data), ctx.run_id),
        )
        conn.commit()
    ctx.add_rows("bronze.business_document", 1)
    return status


def run(settings: Settings | None = None) -> None:
    settings = settings or Settings()
    root = Path(os.environ.get("BUSINESS_DIR", "/data/business"))
    reparse = os.environ.get("BUSINESS_REPARSE") == "1"
    outputs = [Dataset(n, n) for n in OUTPUTS]
    if settings.otlp_endpoint:
        outputs.append(Dataset("tenant/finance", namespace="mimir://platypod"))
    with pipeline_run(JOB, inputs=[Dataset(str(root), namespace=os.environ.get("BUSINESS_NAMESPACE", "file://business"))],
                      outputs=outputs, settings=settings) as run:
        with run.step("reference"):
            businesses = reference.load_businesses(root / "business.yaml")
            reference.write_reference(settings, businesses)
            run.add_rows("silver.business_entity", len(businesses))
        with run.step("discover"):
            with db.connect(settings, "ingest") as conn:
                known = {(e, d): v for e, d, v in conn.execute("select entity, sha256, parser_version from bronze.business_document")}
            todo = []
            for b in businesses:
                for path in discover(root / b["folder"]):
                    key = (b["alias"], sha256(path))
                    if key not in known or (reparse and known[key] != PARSER_VERSION):
                        todo.append((b["alias"], path, key[1]))
            log.info("%d document(s) to load", len(todo))
        with run.step("parse"):
            for entity, path, digest in todo:
                log.info("%s: %s", path.name, load_file(settings, run, root, entity, path, digest))
        with run.step("transform"):
            run_dbt(run, "build", select=MODELS)
            with db.connect(settings, "transform") as conn:
                for table in OUTPUTS[3:]:
                    run.rows[table] = conn.execute(f"select count(*) from {table}").fetchone()[0]
        with run.step("contract"):
            for ds in OUTPUTS:
                run.check_contract(ds)
        # Only after the gate: nothing that failed its contracts is ever published.
        if settings.otlp_endpoint:
            with run.step("publish"):
                publish_business(settings)
        else:
            log.info("OTEL_EXPORTER_OTLP_ENDPOINT not set: skipping the Mimir publish step")
        with db.connect(settings, "transform") as conn:
            problems = [r[0] for sql in (UNRESOLVED_SQL, GAPS_SQL, ORPHANS_SQL) for r in conn.execute(sql)]
        if problems:
            raise NeedsAttention("; ".join(problems))
