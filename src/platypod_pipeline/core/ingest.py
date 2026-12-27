"""Helpers shared by every file-ingesting pipeline (payslips, bank, ...)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path


# Whose figures (a login) and who may see them (a login or group:<name>), in the private reference files.
LOGIN = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
VISIBILITY = re.compile(r"^(group:[a-z0-9][a-z0-9._-]*|[a-z0-9][a-z0-9._-]*)$")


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
