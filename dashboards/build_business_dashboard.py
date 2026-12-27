"""Generates the Grafana "Finance - Business" dashboard (PromQL over the `finance` Mimir tenant).

    python dashboards/build_business_dashboard.py ../stack/src/observability/files/dashboards/finance/business.json

Same conventions as the payslips dashboard: one sample a month, stamped mid-month, and a View switch (month / year
to date / rolling 12 months) that selects the metric-name prefix. Invoiced figures sit on the month of service,
URSSAF figures on the declared month (cash basis, usually two months later). The "to come" row is a snapshot taken
at each pipeline run.
"""

import json
import sys

DS = {"type": "prometheus", "uid": "metrics-finance"}
HOLD = "45d"      # one sample a month
SNAPSHOT = "15d"  # the pipeline runs weekly
P: list[dict] = []


def sel(metric: str, view: bool = False) -> str:
    name = f'__name__=~"finance_business_{"${view}" if view else ""}{metric}"'
    return "{" + name + ', person=~"${person}"}'


def total(metric: str) -> str:
    """Sum of the monthly samples in the selected time range."""
    return f"sum by (person) (sum_over_time({sel(metric)}[$__range]))"


def held(metric: str, view: bool = True) -> str:
    return f"sum by (person) (last_over_time({sel(metric, view)}[{HOLD}]))"


def now(metric: str) -> str:
    return f"sum by (person) (last_over_time({sel(metric)}[{SNAPSHOT}]))"


def tgt(expr, legend="", ref="A", instant=False):
    legend = f"{legend} · {{{{person}}}}" if legend else "{{person}}"
    return {"datasource": DS, "editorMode": "code", "expr": expr, "legendFormat": legend, "refId": ref,
            "range": not instant, "instant": instant}


def panel(kind, title, x, y, w, h, targets, unit, custom=None, options=None, overrides=None, desc=None):
    d = {"id": len(P) + 1, "type": kind, "title": title, "gridPos": {"x": x, "y": y, "w": w, "h": h}, "datasource": DS,
         "targets": targets,
         "fieldConfig": {"defaults": {"unit": unit, "custom": custom or {}, "color": {"mode": "palette-classic"}},
                         "overrides": overrides or []},
         "options": options or {}}
    if kind == "timeseries":
        d["fieldConfig"]["defaults"]["min"] = 0  # amounts and days: a cut axis exaggerates every change
    if desc:
        d["description"] = desc
    P.append(d)
    return d


def stat(title, x, y, w, expr, unit, desc):
    p = panel("stat", title, x, y, w, 4, [tgt(expr, instant=True)], unit,
              options={"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                       "colorMode": "value", "graphMode": "none", "textMode": "auto"}, desc=desc)
    p["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": "blue"}


def right_axis(name: str, unit: str) -> dict:
    return {"matcher": {"id": "byRegexp", "options": f"{name}.*"}, "properties": [
        {"id": "unit", "value": unit}, {"id": "custom.axisPlacement", "value": "right"},
        {"id": "custom.drawStyle", "value": "line"}, {"id": "custom.fillOpacity", "value": 0}]}


ts = {"lineWidth": 2, "fillOpacity": 10, "showPoints": "auto", "spanNulls": False, "lineInterpolation": "stepAfter"}
bars = {"drawStyle": "bars", "fillOpacity": 70, "lineWidth": 1, "barAlignment": 0}
stack = {**ts, "stacking": {"mode": "normal"}, "fillOpacity": 60}
leg = {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}

stat("Invoiced", 0, 0, 4, total("invoiced_eur"), "currencyEUR", "Excluding VAT, by month of service, over the time range.")
stat("Declared to URSSAF", 4, 0, 4, total("turnover_declared_eur"), "currencyEUR", "Turnover declared (cash basis) over the time range.")
stat("Charges", 8, 0, 4, total("urssaf_total_eur"), "currencyEUR",
     "Contributions, training contribution and versement libératoire over the time range.")
stat("Net after charges", 12, 0, 4, total("net_after_charges_eur"), "currencyEUR", "Declared turnover minus charges.")
stat("Charge rate", 16, 0, 4, f'{total("urssaf_total_eur")} / {total("turnover_declared_eur")}', "percentunit",
     "Charges over declared turnover.")
stat("Average daily rate", 20, 0, 4, f'{total("invoiced_eur")} / {total("days_worked")}', "currencyEUR",
     "Invoiced over days billed.")

stat("Waiting to be declared", 0, 4, 6, now("pending_turnover_eur"), "currencyEUR",
     "Invoiced but not yet in a URSSAF declaration, as of the last pipeline run.")
stat("Invoices waiting", 6, 4, 6, now("pending_invoices"), "none", "Number of invoices not yet declared.")
stat("Next URSSAF payment (expected)", 12, 4, 6, now("next_payment_eur"), "currencyEUR",
     "Pending invoices expected in the next declaration, at the latest declared rates. An estimate.")
stat("Cash to set aside", 18, 4, 6, now("set_aside_eur"), "currencyEUR",
     "Charges on everything invoiced and not yet declared, at the latest declared rates.")

panel("timeseries", "Invoiced vs declared (${view:text})", 0, 8, 24, 8, [
    tgt(held("invoiced_eur"), "Invoiced"), tgt(held("turnover_declared_eur"), "Declared", "B"),
    tgt(held("net_after_charges_eur"), "Net after charges", "C")], "currencyEUR", ts, leg,
    desc="Invoiced sits on the month of service, declared on the month the client paid: the gap is the payment delay.")
panel("timeseries", "Charges (${view:text})", 0, 16, 12, 8, [
    tgt(held("urssaf_contributions_eur"), "Contributions"), tgt(held("urssaf_cfp_eur"), "Training (CFP)", "B"),
    tgt(held("income_tax_vl_eur"), "Versement libératoire", "C")], "currencyEUR", stack, leg)
panel("timeseries", "Effective charge rate", 12, 16, 12, 8, [
    tgt(f'sum by (person) (last_over_time({sel("effective_charge_rate_percent")}[{HOLD}]))', "Rate")],
    "percent", ts, leg, desc="Per declaration. Rounding to whole euros moves it by a few hundredths.")["fieldConfig"]["defaults"].update(
    max=40, decimals=1)
panel("timeseries", "Days billed and daily rate", 0, 24, 12, 8, [
    tgt(f'sum by (person) (last_over_time({sel("days_worked")}[{HOLD}]))', "Days"),
    tgt(f'sum by (person) (last_over_time({sel("daily_rate_eur")}[{HOLD}]))', "Daily rate", "B")],
    "none", bars, leg, overrides=[right_axis("Daily rate", "currencyEUR")])
panel("timeseries", "Payment delay (months from invoice to declaration)", 12, 24, 12, 8, [
    tgt(f'max by (person) (last_over_time({sel("payment_lag_months")}[{HOLD}]))', "Months")], "none", ts, leg,
    desc="By month of service, known once the invoice has been declared.")

view = {
    "name": "view", "label": "View", "type": "custom", "query": "Monthly : (),Year to date : (ytd_),Rolling 12 months : (r12_)",
    "current": {"text": "Monthly", "value": "()", "selected": True},
    "options": [{"text": "Monthly", "value": "()", "selected": True},
                {"text": "Year to date", "value": "(ytd_)", "selected": False},
                {"text": "Rolling 12 months", "value": "(r12_)", "selected": False}],
    "includeAll": False, "multi": False, "hide": 0,
}
QUERY = 'label_values({__name__=~"finance_business_(invoiced_eur|pending_invoices)"}, person)'
person = {
    "name": "person", "label": "Person", "type": "query", "datasource": DS,
    "query": {"query": QUERY, "refId": "person"}, "definition": QUERY,
    "includeAll": True, "allValue": ".+", "multi": True, "current": {"text": "All", "value": "$__all"},
    "refresh": 2, "sort": 1, "hide": 0,
}
dash = {"uid": "finance-business", "title": "Finance - Business", "tags": ["finance", "business"], "timezone": "browser",
        "schemaVersion": 39, "version": 1, "refresh": "", "time": {"from": "now-1y", "to": "now"},
        "description": "Micro-entrepreneur figures published by finance-pipelines into the `finance` Mimir tenant: "
                       "invoices, URSSAF declarations and what is still to be declared.",
        "panels": P, "templating": {"list": [view, person]}, "annotations": {"list": []}}

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "business.json"
    json.dump(dash, open(out, "w"), indent=2, ensure_ascii=False)
    print(f"{len(P)} panels -> {out}")
