"""Generates the Grafana "Finance - Business" dashboard (PromQL over the `finance` Mimir tenant).

    python dashboards/build_business_dashboard.py ../stack/src/observability/files/dashboards/finance/business.json

Top to bottom: a few totals, where each month of work goes (URSSAF, VAT, income tax, what is kept) as a chart and a
table, the activity over time, then plain-language notes with the official pages.

The split and the totals are a snapshot of the latest pipeline run (estimates change as documents arrive), with the
month of work as a label. The panels below it are historical samples, one a month: invoiced figures on the month of
service, URSSAF figures on the declared month (cash basis, usually two months later). All time series share the
cursor.
"""

import json
import pathlib
import sys

DS = {"type": "prometheus", "uid": "metrics-finance"}
HOLD = "45d"      # one sample a month
SNAPSHOT = "15d"  # the pipeline runs weekly
P: list[dict] = []


def sel(metric: str) -> str:
    return f'{{__name__="finance_business_{metric}", person=~"${{person}}"}}'


def held(metric: str) -> str:
    return f"sum by (person) (last_over_time({sel(metric)}[{HOLD}]))"


def now(metric: str) -> str:
    return f"sum by (person) (last_over_time({sel(metric)}[{SNAPSHOT}]))"


def split(parts: str, by: str = "person") -> str:
    """The latest estimate, under the VAT assumption picked at the top, for the given parts."""
    selector = f'finance_business_split_eur{{person=~"${{person}}", vat="${{vat}}", part=~"{parts}"}}'
    return f"sum by ({by}) (last_over_time({selector}[{SNAPSHOT}]))"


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


def stat(title, x, y, w, expr, unit, desc, color="blue"):
    p = panel("stat", title, x, y, w, 4, [tgt(expr, instant=True)], unit,
              options={"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                       "colorMode": "value", "graphMode": "none", "textMode": "auto"}, desc=desc)
    p["fieldConfig"]["defaults"].update(color={"mode": "fixed", "fixedColor": color}, decimals=0)


def right_axis(name: str, unit: str) -> dict:
    return {"matcher": {"id": "byRegexp", "options": f"{name}.*"}, "properties": [
        {"id": "unit", "value": unit}, {"id": "custom.axisPlacement", "value": "right"},
        {"id": "custom.drawStyle", "value": "line"}, {"id": "custom.fillOpacity", "value": 0}]}


# part -> (name shown, colour). Paid is the dark shade of a tax, still to pay the light one.
PARTS = {
    "received": ("Client has paid", "gray"),
    "urssaf_paid": ("URSSAF paid", "dark-blue"),
    "urssaf_due": ("URSSAF to pay", "light-blue"),
    "vat_due": ("VAT to pay", "orange"),
    "income_tax_paid": ("Income tax paid", "dark-purple"),
    "income_tax_due": ("Income tax to pay", "light-purple"),
    "kept": ("Yours to keep", "green"),
}
STACKED = [k for k in PARTS if k != "received"]
MONTH = "month\\part"  # the name Grafana gives the row column of its "grouping to matrix" transformation


def named(column: str, name: str, color: str | None = None, extra=()) -> dict:
    props = [{"id": "displayName", "value": name}, *extra]
    if color:
        props.append({"id": "color", "value": {"mode": "fixed", "fixedColor": color}})
    return {"matcher": {"id": "byName", "options": column}, "properties": props}


def monthly(parts: list[str]) -> tuple[list[dict], list[dict]]:
    """One row per month of work, one column per part: the query and the transformations."""
    query = {"datasource": DS, "editorMode": "code", "expr": split("|".join(parts), "month, part"), "refId": "A",
             "instant": True, "range": False, "format": "table"}
    return [query], [
        {"id": "groupingToMatrix", "options": {"columnField": "part", "rowField": "month", "valueField": "Value"}},
        {"id": "convertFieldType", "options": {"conversions": [{"targetField": MONTH, "destinationType": "time"}]}},
        {"id": "sortBy", "options": {"sort": [{"field": MONTH}]}},
        {"id": "organize", "options": {"indexByName": {MONTH: 0, **{k: i + 1 for i, k in enumerate(parts)}}}},
    ]


EUR = "currency:financial:€"  # whole figures, never shortened to "€127k"

ts = {"lineWidth": 2, "fillOpacity": 10, "showPoints": "auto", "spanNulls": False, "lineInterpolation": "stepAfter"}
bars = {"drawStyle": "bars", "fillOpacity": 70, "lineWidth": 1, "barAlignment": 0}
stack = {**ts, "stacking": {"mode": "normal"}, "fillOpacity": 60}
leg = {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}

stat("Billed to the client", 0, 0, 6, split("|".join(STACKED)), EUR,
     "Everything invoiced so far. With VAT on top, it includes that VAT.")
stat("Taxes already paid", 6, 0, 6, split("urssaf_paid|income_tax_paid"), EUR,
     "URSSAF declarations, versement libératoire included.")
stat("Taxes still to pay", 12, 0, 6, split("urssaf_due|vat_due|income_tax_due"), EUR,
     "URSSAF, VAT and income tax on the work invoiced so far. An estimate; CFE not included.", "orange")
stat("Yours to keep", 18, 0, 6, split("kept"), EUR, "What is left of the billed amount after all of the above.", "green")
stat("Next URSSAF payment", 18, 4, 6, now("next_payment_eur"), EUR,
     "Invoices expected in the next declaration, at the latest declared rates. An estimate.")
panel("bargauge", "Still to pay, by tax", 0, 4, 18, 4,
      [{**tgt(split("urssaf_due|vat_due|income_tax_due", "part"), instant=True), "legendFormat": "{{part}}"}],
      EUR, overrides=[named(k, PARTS[k][0].removesuffix(" to pay"), PARTS[k][1]) for k in
                                ("urssaf_due", "vat_due", "income_tax_due")],
      options={"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "orientation": "horizontal",
               "displayMode": "basic", "showUnfilled": True},
      )["fieldConfig"]["defaults"].update(decimals=0, min=0)

targets, transforms = monthly(STACKED)
chart = panel("timeseries", "Where each month of work goes", 0, 8, 24, 11, targets, EUR,
              {"drawStyle": "bars", "fillOpacity": 85, "lineWidth": 0, "barWidthFactor": 0.6,
               "stacking": {"mode": "normal", "group": "A"}},
              {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi", "sort": "none"}},
              [named(k, *PARTS[k]) for k in STACKED],
              desc="Each bar is what was billed for that month's work, cut into what each tax takes and what is left.")
chart["transformations"] = transforms
del chart["fieldConfig"]["defaults"]["min"]  # income tax overpaid is negative and must stay visible

targets, transforms = monthly(list(PARTS))
table = panel("table", "Month by month", 0, 19, 24, 15, targets, EUR, {"align": "right"},
              {"showHeader": True, "footer": {"show": True, "reducer": ["sum"], "fields": ""}},
              [named(MONTH, "Month of work", extra=[{"id": "unit", "value": "time:MMMM YYYY"},
                                                     {"id": "custom.align", "value": "left"},
                                                     {"id": "custom.footer.reducers", "value": []}]),
               *[named(k, v[0]) for k, v in PARTS.items()]],
              desc="“Client has paid” is not one of the slices: it shows which months have been settled.")
table["transformations"] = transforms
table["fieldConfig"]["defaults"].update(decimals=0)
table["fieldConfig"]["defaults"]["custom"]["footer"] = {"reducers": ["sum"]}

panel("timeseries", "URSSAF charges, by month declared", 0, 34, 12, 8, [
    tgt(held("urssaf_contributions_eur"), "Contributions"), tgt(held("urssaf_cfp_eur"), "Training (CFP)", "B"),
    tgt(held("income_tax_vl_eur"), "Versement libératoire", "C")], "currencyEUR", stack, leg)
panel("timeseries", "Days billed and daily rate", 12, 34, 12, 8, [
    tgt(held("days_worked"), "Days"), tgt(held("daily_rate_eur"), "Daily rate", "B")],
    "none", bars, leg, overrides=[right_axis("Daily rate", "currencyEUR")])
panel("timeseries", "URSSAF charge rate", 0, 42, 12, 8, [tgt(held("effective_charge_rate_percent"), "Rate")],
    "percent", ts, leg, desc="Per declaration. Rounding to whole euros moves it by a few hundredths.")["fieldConfig"]["defaults"].update(
    max=40, decimals=1)
panel("timeseries", "Payment delay (months from invoice to declaration)", 12, 42, 12, 8, [
    tgt(f'max by (person) (last_over_time({sel("payment_lag_months")}[{HOLD}]))', "Months")], "none", ts, leg,
    desc="By month of service, known once the invoice has been declared.")

NOTES = pathlib.Path(__file__).with_name("business_notes.md").read_text()
P.append({"id": len(P) + 1, "type": "text", "title": "How to read this, and what is owed to whom",
          "gridPos": {"x": 0, "y": 50, "w": 24, "h": 52}, "options": {"mode": "markdown", "content": NOTES}})

vat = {
    "name": "vat", "label": "VAT", "type": "custom",
    "query": "Comes out of what was billed : included,The client pays it on top : on_top",
    "current": {"text": "Comes out of what was billed", "value": "included", "selected": True},
    "options": [{"text": "Comes out of what was billed", "value": "included", "selected": True},
                {"text": "The client pays it on top", "value": "on_top", "selected": False}],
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
                       "invoices, URSSAF declarations and an estimate of the taxes on them.",
        "graphTooltip": 1, "panels": P, "templating": {"list": [vat, person]}, "annotations": {"list": []}}

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "business.json"
    json.dump(dash, open(out, "w"), indent=2, ensure_ascii=False)
    print(f"{len(P)} panels -> {out}")
