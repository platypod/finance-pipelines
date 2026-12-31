"""The private description of the businesses, next to their documents (never in this public repo):

    <BUSINESS_DIR>/business.yaml
    businesses:
      - alias: alice-freelance    # series and table key
        person: alice             # whose business (login)
        visibility: alice         # who may see its figures: a login or group:<name>
        folder: alice             # every PDF under it (any depth) is an invoice or a URSSAF declaration
        # optional, for the tax estimate:
        vat_since: 2026-01-01     # VAT liability from that day (default: derived from the declarations)
        tax_parts: 1              # household tax parts (default 1)
        other_income: 0           # other yearly taxable income of the household (default 0)
"""

from __future__ import annotations

import datetime as dt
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
        vat_since, tax_parts, other_income = b.get("vat_since"), b.get("tax_parts", 1), b.get("other_income", 0)
        if vat_since is not None and type(vat_since) is not dt.date:
            errors.append(f"{where}: vat_since must be a date (YYYY-MM-DD), got {vat_since!r}")
        if not isinstance(tax_parts, (int, float)) or tax_parts < 1:
            errors.append(f"{where}: tax_parts must be a number of at least 1, got {tax_parts!r}")
        if not isinstance(other_income, (int, float)) or other_income < 0:
            errors.append(f"{where}: other_income must be a positive number")
        aliases.add(alias)
        out.append({"alias": alias, "person": person, "visibility": visibility, "folder": folder,
                    "vat_since": vat_since, "tax_parts": tax_parts, "other_income": other_income})
    if not out:
        errors.append("no business declared")
    if errors:
        raise ReferenceError(f"{path.name}: " + "; ".join(errors))
    return out


def write_reference(settings: Settings, businesses: list[dict]) -> None:
    """Replace silver.business_entity: the YAML file is the single source of truth."""
    with db.connect(settings, "transform", autocommit=False) as conn:
        conn.execute("delete from silver.business_entity")
        conn.execute("delete from silver.business_tax_setting")
        for b in businesses:
            conn.execute("insert into silver.business_entity (alias, person, visibility) values (%s, %s, %s)",
                         (b["alias"], b["person"], b["visibility"]))
            conn.execute("insert into silver.business_tax_setting (alias, vat_since, tax_parts, other_income)"
                         " values (%s, %s, %s, %s)", (b["alias"], b["vat_since"], b["tax_parts"], b["other_income"]))
        conn.commit()
