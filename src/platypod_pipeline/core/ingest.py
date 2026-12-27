"""Helpers shared by every file-ingesting pipeline (payslips, bank, ...)."""

from __future__ import annotations

import hashlib
from pathlib import Path


class NeedsAttention(RuntimeError):
    """Some input could not be parsed. Raised AFTER everything good has been loaded and published, so the run is
    marked failed (Job, ops.pipeline_run, OpenLineage FAIL) without losing data."""


def sha256(path: Path) -> str:
    """Content hash used as the idempotency key of a bronze file registry."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
