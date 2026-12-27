"""Text of an invoice or a URSSAF declaration -> typed figures, with self-checks.

Four layouts, all with a text layer: two invoice templates, the URSSAF "récapitulatif" and the older "accusé de
réception". Only finance fields are read: the IBAN, BIC, addresses, e-mail and SIRET that these documents carry are
never extracted. Numbers are returned as strings ("1234.50"), dates as ISO strings, so the result is JSON as is.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pdfplumber

MONTHS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
          "novembre", "decembre"]
AMOUNT = r"\d{1,3}(?: \d{3})*(?:,\d+)?"
DATE = r"\d{2}/\d{2}/\d{4}"
ACTIVITIES = ("bnc", "bic_sales", "bic_services", "lmtc")
# Codes of the "accusé de réception": contributions and the versement libératoire, per activity.
CONTRIBUTION_CODES = {"791": "bnc", "528": "bic_sales", "538": "bic_services"}
VL_CODES = {"573": "bnc", "510": "bic_sales", "520": "bic_services"}
CFP_CODE = "578"


@dataclass
class Parsed:
    kind: str                       # invoice | urssaf
    layout: str
    data: dict
    warnings: list[str] = field(default_factory=list)


def read_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def normalise(text: str) -> str:
    text = re.sub(r"[\u00a0\u2009\u202f]", " ", text).replace("\u2019", "'")
    return "\n".join(" ".join(line.split()) for line in text.splitlines())


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def num(text: str) -> Decimal:
    return Decimal(text.replace(" ", "").replace(",", "."))


def iso(text: str) -> str:
    return datetime.strptime(text, "%d/%m/%Y").date().isoformat()


def _find(pattern: str, text: str) -> re.Match | None:
    return re.search(pattern, text, re.M)


def parse_text(text: str) -> Parsed | None:
    """None when the document is none of the known layouts."""
    text = normalise(text)
    if _find(r"^Facture n°", text):
        return _invoice(text)
    if "Récapitulatif de votre déclaration" in text:
        return _recap(text)
    if "accusé de réception" in text and "micro-social" in text:
        return _receipt(text)
    return None


# --- invoices -------------------------------------------------------------------------------------------------

def _invoice(text: str) -> Parsed:
    warnings: list[str] = []

    def need(name: str, pattern: str) -> re.Match | None:
        m = _find(pattern, text)
        if not m:
            warnings.append(f"missing {name}")
        return m

    data: dict = {}
    if m := need("invoice number", r"^Facture n°\s*(\d{5,})"):
        data["invoice_number"] = m[1]
    if m := need("date", rf"^Date ({DATE})"):
        data["issue_date"] = iso(m[1])
    if m := need("service period", rf"^Période ({DATE}) - ({DATE})"):
        data["service_start"], data["service_end"] = iso(m[1]), iso(m[2])
    if m := need("days", r"^Nombre de jours (\d+(?:,\d+)?)$"):
        data["days"] = str(num(m[1]))
    if m := need("amount excl. VAT", rf"^Montant hors taxe ({AMOUNT}) ?€"):
        data["amount_ht"] = str(num(m[1]))
    if m := need("VAT rate", r"^Taux TVA (\d+(?:,\d+)?) ?%"):
        data["vat_rate"] = str(num(m[1]))
    if m := need("total", rf"^TOTAL ({AMOUNT}) ?€"):
        data["amount_total"] = str(num(m[1]))
    if m := need("client", r"^Facturer à\n(.+)$"):
        data["client_name"] = m[1]
    if m := _find(r"(?:Bon de commande|N° de commande de [^:\n]+) ?: ?N° ?(\S+)", text):
        data["client_order_ref"] = m[1]
    layout = "invoice_v2" if "N° de commande de" in text else "invoice_v1"

    if {"amount_ht", "vat_rate", "amount_total"} <= data.keys():
        expected = Decimal(data["amount_ht"]) * (1 + Decimal(data["vat_rate"]) / 100)
        if abs(expected - Decimal(data["amount_total"])) > Decimal("0.01"):
            warnings.append(f"total {data['amount_total']} is not amount excl. VAT plus VAT")
    if data.get("service_start", "") > data.get("service_end", "9999"):
        warnings.append("service period ends before it starts")
    if "days" in data and Decimal(data["days"]) <= 0:
        warnings.append("number of days is not positive")
    return Parsed("invoice", layout, data, warnings)


# --- URSSAF declarations --------------------------------------------------------------------------------------

def _period(text: str, pattern: str, warnings: list[str]) -> str | None:
    m = _find(pattern, text)
    if m and fold(m[1]) in MONTHS:
        return f"{m[2]}-{MONTHS.index(fold(m[1])) + 1:02d}-01"
    warnings.append("missing declaration period")
    return None


def _line(activity: str, turnover, contributions, cfp, vl, rates: dict) -> dict:
    return {"activity": activity, "turnover": turnover, "contributions": contributions, "cfp": cfp, "vl_tax": vl, **rates}


def _check_declaration(data: dict, warnings: list[str]) -> None:
    """Shared arithmetic: lines add up to the totals, each amount matches its rate, what was paid is what was due."""
    lines = data["lines"]
    for key in ("turnover", "contributions", "cfp", "vl_tax"):
        if data.get(key) is not None and sum((l[key] or Decimal(0) for l in lines), Decimal(0)) != data[key]:
            warnings.append(f"{key}: the activity lines do not add up to the total")
    if None not in (data.get("total_due"), data.get("contributions"), data.get("cfp"), data.get("vl_tax")):
        if data["contributions"] + data["cfp"] + data["vl_tax"] != data["total_due"]:
            warnings.append("contributions + CFP + versement libératoire is not the total due")
    for l in lines:
        for amount, rate in (("contributions", "contributions_rate"), ("cfp", "cfp_rate"), ("vl_tax", "vl_rate")):
            if l[amount] is not None and l.get(rate) is not None and abs(l["turnover"] * l[rate] / 100 - l[amount]) > 1:
                warnings.append(f"{l['activity']}: {amount} {l[amount]} does not match {l[rate]}% of {l['turnover']}")
    if data.get("paid_amount") is not None and data.get("total_due") is not None and data["paid_amount"] != data["total_due"]:
        warnings.append(f"paid {data['paid_amount']} differs from the total due {data['total_due']}")


def _finish(layout: str, data: dict, warnings: list[str]) -> Parsed:
    lines = data["lines"]
    if not lines and data.get("turnover"):
        warnings.append("no activity line read")
    _check_declaration(data, warnings)
    # The oldest récapitulatifs print no CFP rate on the line: derive it (one decimal, as published) for forecasts.
    for l in lines:
        if l.get("cfp_rate") is None and l["cfp"] is not None and l["turnover"]:
            l["cfp_rate"] = (l["cfp"] * 100 / l["turnover"]).quantize(Decimal("0.1"))
    for l in lines:
        for k, v in l.items():
            if isinstance(v, Decimal):
                l[k] = str(v)
    return Parsed("urssaf", layout, {k: str(v) if isinstance(v, Decimal) else v for k, v in data.items()}, warnings)


def _recap(text: str) -> Parsed:
    warnings: list[str] = []
    data: dict = {"period": _period(text, r"simplifié - (\S+) (\d{4})$", warnings), "lines": []}
    cell = rf"(?:({AMOUNT}) ?€|-)"

    if m := _find(rf"^(.*?) ?({AMOUNT}) € ({AMOUNT}) € ({AMOUNT}) € ({DATE}) (.+)$", text):
        data.update(channel=m[1].strip() or None, paid_amount=num(m[4]), payment_date=iso(m[5]), payment_mode=m[6])
    if m := _find(rf"^Montant totaux ({AMOUNT}) € ({AMOUNT}) € ({AMOUNT}) € ({AMOUNT}) € ({AMOUNT}) €", text):
        data.update(zip(("turnover", "total_due", "contributions", "cfp", "vl_tax"), map(num, m.groups())))
    else:
        warnings.append("missing totals row")

    rows = text.splitlines()
    for i, row in enumerate(rows):
        m = re.match(rf"^(Recettes des activités libérales|Chiffre d'affaires des activités de) ({AMOUNT}) ?€ {cell} {cell} {cell} {cell}$", row)
        if not m or not num(m[2]):
            continue
        following = rows[i + 1] if i + 1 < len(rows) else ""
        if m[1].startswith("Recettes"):
            activity = "bnc"
        else:
            activity = next((a for word, a in (("ventes", "bic_sales"), ("prestations", "bic_services"), ("location", "lmtc"))
                             if following.startswith(word)), None)
            if activity is None:
                warnings.append("unknown activity line")
                continue
        turnover, _, contributions, cfp, vl = (num(g) if g else None for g in m.groups()[1:])
        printed = [num(r) for r in re.findall(r"\((\d+(?:,\d+)?)%\)", following)]
        # "(28%) (25,60%) (0,20%) (2,20%)" or, on older ones, "(25,6%) (2,2%)"
        rates = dict(zip(("contributions_rate", "cfp_rate", "vl_rate"), printed[1:])) if len(printed) == 4 else dict(
            zip(("contributions_rate", "vl_rate"), printed))
        rates = {"contributions_rate": None, "cfp_rate": None, "vl_rate": None, **rates}
        data["lines"].append(_line(activity, turnover, contributions, cfp, vl, rates))

    if data["lines"] and all(l["cfp"] is None for l in data["lines"]) and data.get("cfp") is not None:
        max(data["lines"], key=lambda l: l["turnover"])["cfp"] = data["cfp"]  # CFP only printed on the totals row
    return _finish("urssaf_recap", data, warnings)


def _receipt(text: str) -> Parsed:
    warnings: list[str] = []
    data: dict = {"period": _period(text, r"^Millésime de la déclaration (\S+) (\d{4})$", warnings), "lines": []}
    if m := _find(rf"^Date et heure de la déclaration le ({DATE})", text):
        data["declared_on"] = iso(m[1])
    if m := _find(rf"^Date et heure d'échéance le ({DATE})", text):
        data["due_date"] = iso(m[1])

    turnover = {}
    for activity, label in (("bic_sales", "des ventes de marchandises"),
                            ("bic_services", "des prestations de services commerciales ou artisanales"),
                            ("bnc", "des autres prestations de services")):
        if m := _find(rf"^Chiffre d'affaires {label} ({AMOUNT}) ?€", text):
            turnover[activity] = num(m[1])
        else:
            warnings.append(f"missing turnover line: {activity}")

    amounts: dict[str, tuple[Decimal, Decimal]] = {}  # code -> (rate, amount)
    for code, rate, amount in re.findall(rf"^(\d{{3}}) - .*?(\d+,\d+)% ({AMOUNT}) ?€$", text, re.M):
        amounts[code] = (num(rate), num(amount))

    cfp_rate, cfp = amounts.get(CFP_CODE, (None, Decimal(0)))
    main = max(turnover, key=turnover.get, default=None)
    for activity, value in turnover.items():
        if not value:
            continue
        c_code = next(c for c, a in CONTRIBUTION_CODES.items() if a == activity)
        v_code = next(c for c, a in VL_CODES.items() if a == activity)
        c_rate, contributions = amounts.get(c_code, (None, None))
        v_rate, vl = amounts.get(v_code, (None, Decimal(0)))
        if contributions is None:
            warnings.append(f"{activity}: no contribution line (code {c_code})")
        single = sum(1 for v in turnover.values() if v) == 1
        data["lines"].append(_line(activity, value, contributions, cfp if activity == main else Decimal(0), vl,
                                   {"contributions_rate": c_rate, "cfp_rate": cfp_rate if single else None, "vl_rate": v_rate}))

    data["turnover"] = sum(turnover.values(), Decimal(0))
    data["contributions"] = sum((a for c, (_, a) in amounts.items() if c in CONTRIBUTION_CODES), Decimal(0))
    data["cfp"] = cfp
    data["vl_tax"] = sum((a for c, (_, a) in amounts.items() if c in VL_CODES), Decimal(0))
    if m := _find(rf"^Montant à payer ({AMOUNT}) ?€", text):
        data["total_due"] = num(m[1])
    else:
        warnings.append("missing total due")
    if m := _find(rf"^Paiement par (.+?) enregistré le ({DATE}) ({AMOUNT}) ?€", text):
        data.update(payment_mode=m[1], payment_date=iso(m[2]), paid_amount=num(m[3]))
    return _finish("urssaf_receipt", data, warnings)
