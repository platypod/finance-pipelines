"""The private description of the businesses, next to their documents (never in this public repo):

    <BUSINESS_DIR>/business.yaml
    businesses:
      - alias: alice-freelance    # series and table key
        person: alice             # whose business (login)
        visibility: alice         # who may see its figures: a login or group:<name>
        folder: alice             # every PDF under it (any depth) is an invoice or a URSSAF declaration
"""

from __future__ import annotations

from pathlib import Path

import yaml

from ...core import db
from ...core.config import Settings
from ...core.ingest import LOGIN, VISIBILITY


class ReferenceError(ValueError):
    """Invalid business.yaml; the message lists every problem found."""


def load_businesses(path: Path) -> list[dict]:
    if not path.exists():
        raise ReferenceError(f"{path.name} is missing: it says whose business each folder is")
    doc = yaml.safe_load(path.read_text()) or {}
    errors: list[str] = []
    out, aliases = [], set()
    for i, b in enumerate(doc.get("businesses") or [], 1):
        where = f"businesses[{i}]"
        alias, person, visibility, folder = (str(b.get(k, "")).strip() for k in ("alias", "person", "visibility", "folder"))
        if not LOGIN.match(alias) or alias in aliases:
            errors.append(f"{where}: alias missing, duplicated or not a lower-case name ({alias!r})")
        if not LOGIN.match(person):
            errors.append(f"{where}: person {person!r} must be a lower-case login")
        if not VISIBILITY.match(visibility):
            errors.append(f"{where}: visibility must be a login or group:<name>, got {visibility!r}")
        root = path.parent.resolve()
        if not folder or not (root / folder).resolve().is_relative_to(root) or not (root / folder).is_dir():
            errors.append(f"{where}: folder {folder!r} is not a directory under {path.parent}")
        aliases.add(alias)
        out.append({"alias": alias, "person": person, "visibility": visibility, "folder": folder})
    if not out:
        errors.append("no business declared")
    if errors:
        raise ReferenceError(f"{path.name}: " + "; ".join(errors))
    return out


def write_reference(settings: Settings, businesses: list[dict]) -> None:
    """Replace silver.business_entity: the YAML file is the single source of truth."""
    with db.connect(settings, "transform", autocommit=False) as conn:
        conn.execute("delete from silver.business_entity")
        for b in businesses:
            conn.execute("insert into silver.business_entity (alias, person, visibility) values (%s, %s, %s)",
                         (b["alias"], b["person"], b["visibility"]))
        conn.commit()
