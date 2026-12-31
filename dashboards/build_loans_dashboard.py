"""Generates the "Finance - Loans" dashboard and simulator for the SHARED Grafana (Postgres datasource uid `finance-pg`).

    python dashboards/build_loans_dashboard.py ../stack/src/observability/files/dashboards/finance/loans.json

Reads gold.loan_schedule, and calls the gold.loan_simul* functions (migrations/002_loans.sql) with what is typed in the
boxes at the top. A scenario lives in the page's address: bookmark or share the link to keep it.
The datasource is not scoped per user, see the stack's grafana config-map.
"""

import json
import sys

DS = {"type": "grafana-postgresql-datasource", "uid": "finance-pg"}
T = "gold.loan_schedule"
LOANS = "loan IN ($loans)"
PAID, TODO = "due_date <= current_date", "due_date > current_date"
N = 3  # one-off payments that can be simulated
# :sqlstring quotes and escapes what people type
SCENARIO = ("${simulated:sqlstring}, ARRAY[" + ", ".join(f"${{amount{i}:sqlstring}}" for i in range(1, N + 1)) + "]::text[], ARRAY["
            + ", ".join(f"${{date{i}:sqlstring}}" for i in range(1, N + 1)) + "]::text[], ${monthly:sqlstring}, ${monthly_from:sqlstring}, ${effect:sqlstring}")
PLANNED, SIMULATED = "As planned", "Simulated"
GREEN, BLUE, ORANGE, PURPLE, GREY = "green", "blue", "orange", "purple", "#8e8e8e"
_id = [0]


def sql(q, ref="A", fmt="table"):
    return {"datasource": DS, "editorMode": "code", "format": fmt, "rawQuery": True, "rawSql": q, "refId": ref}


def panel(kind, title, x, y, w, h, targets, unit="short", options=None, overrides=None, desc=None, custom=None, **defaults):
    _id[0] += 1
    d = {"id": _id[0], "type": kind, "title": title, "gridPos": {"x": x, "y": y, "w": w, "h": h}, "datasource": DS, "targets": targets,
         "fieldConfig": {"defaults": {"unit": unit, "custom": custom or {}, "color": {"mode": "palette-classic"}, **defaults},
                         "overrides": overrides or []},
         "options": options or {}}
    if desc:
        d["description"] = desc
    return d


def row(title, y):
    _id[0] += 1
    return {"id": _id[0], "type": "row", "title": title, "collapsed": False, "panels": [], "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}}


def stat(title, x, y, w, q, unit, color, desc):
    p = panel("stat", title, x, y, w, 4, [sql(q)], unit, desc=desc,
              options={"reduceOptions": {"calcs": ["lastNotNull"], "fields": "/.*/", "values": False}, "colorMode": "value",
                       "graphMode": "none", "textMode": "value"})
    p["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": color}
    return p


def override(name, **props):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": k.replace("__", "."), "value": v} for k, v in props.items()]}


def color(name, c):
    return override(name, color={"mode": "fixed", "fixedColor": c})


def eur(x, cents=False):
    """Written out in SQL: Grafana's euro unit shortens 185 234 to 185K."""
    return f"replace(to_char({x}, 'FM999G999G990{'D00' if cents else ''}'), ',', ' ') || ' €'"


def summary(column):
    return f"SELECT {column} FROM gold.loan_simulation_summary({SCENARIO})"


def part(x, when):
    return eur(f"coalesce(sum({x}) FILTER (WHERE s.{when}), 0)")


right = lambda *names: [override(n, custom__align="right") for n in names]
curve = {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 10, "showPoints": "never", "axisSoftMin": 0, "spanNulls": True}
legend = {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi", "sort": "desc"}}
table = {"showHeader": True, "footer": {"show": False}, "cellHeight": "sm"}

P = [
    row("Where the loans stand today", 0),
    stat("Still owed", 0, 1, 5, f"SELECT {eur(f'''sum(principal + extra) FILTER (WHERE {TODO})''')} FROM {T} WHERE {LOANS}", "string", ORANGE,
         "Capital left to repay after the instalments due up to today."),
    stat("Repaid so far", 5, 1, 5, f"SELECT {eur(f'''coalesce(sum(principal + extra) FILTER (WHERE {PAID}), 0)''')} FROM {T} WHERE {LOANS}", "string", GREEN,
         "Capital only: interest and insurance are not included."),
    stat("Interest paid", 10, 1, 4, f"SELECT {eur(f'''coalesce(sum(interest) FILTER (WHERE {PAID}), 0)''')} FROM {T} WHERE {LOANS}", "string", PURPLE,
         "Interest in the instalments due up to today."),
    stat("Interest to come", 14, 1, 5, f"SELECT {eur(f'''coalesce(sum(interest) FILTER (WHERE {TODO}), 0)''')} FROM {T} WHERE {LOANS}", "string", PURPLE,
         "Interest still to pay if nothing changes."),
    stat("Everything repaid on", 19, 1, 5, f"SELECT to_char(max(due_date), 'DD/MM/YYYY') FROM {T} WHERE {LOANS}", "string", BLUE,
         "Last instalment of the last loan, at the current pace."),
    panel("table", "Loan by loan", 0, 5, 24, 5, [sql(
        f"SELECT l.label AS \"Loan\", {eur('l.principal')} AS \"Borrowed\", l.annual_rate AS \"Rate\", "
        f"{eur(f'max(s.instalment + s.insurance) FILTER (WHERE s.n = (SELECT min(z.n) FROM {T} z WHERE z.loan = s.loan AND z.{TODO}))', True)} AS \"Next payment\", "
        f"{part('s.principal + s.extra', PAID)} AS \"Repaid\", coalesce(sum(s.principal + s.extra) FILTER (WHERE s.{PAID}), 0) / l.principal AS \"Progress\", "
        f"{part('s.principal + s.extra', TODO)} AS \"Still owed\", "
        f"{part('s.interest', PAID)} AS \"Interest paid\", {part('s.interest', TODO)} AS \"Interest to come\", "
        f"{part('s.insurance', PAID)} AS \"Insurance paid\", {part('s.insurance', TODO)} AS \"Insurance to come\", "
        f"{eur('l.upfront_fees')} AS \"Upfront fees\", to_char(max(s.due_date), 'MM/YYYY') AS \"Ends\", count(*) FILTER (WHERE s.{TODO}) AS \"Payments left\" "
        f"FROM gold.loan l JOIN {T} s USING (loan) WHERE l.{LOANS} GROUP BY l.loan ORDER BY max(s.due_date) DESC")], "short", table,
        right("Borrowed", "Next payment", "Repaid", "Still owed", "Interest paid", "Interest to come", "Insurance paid", "Insurance to come", "Upfront fees")
        + [override("Rate", unit="percent"),
           override("Progress", unit="percentunit", min=0, max=1, custom__cellOptions={"type": "gauge", "mode": "basic"}, custom__width=150)],
        custom={"minWidth": 60, "wrapHeaderText": True},
        desc="Next payment includes the insurance. Upfront fees (file, guarantee) were paid once at the start."),
    panel("timeseries", "Still owed over time", 0, 10, 12, 9, [sql(
        f"SELECT due_date::timestamp AS time, label AS metric, closing AS value FROM {T} WHERE {LOANS} ORDER BY 1", fmt="time_series")],
        "currencyEUR", legend, custom={**curve, "stacking": {"mode": "none"}}, decimals=0,
        desc="Past and future, at the current pace. The vertical line is today."),
    panel("barchart", "What the payments are made of, by year", 12, 10, 12, 9, [sql(
        f"SELECT to_char(due_date, 'YYYY') AS \"Year\", sum(principal + extra) AS \"Capital\", sum(interest) AS \"Interest\", "
        f"sum(insurance + fee) AS \"Insurance and fees\" FROM {T} WHERE {LOANS} GROUP BY 1 ORDER BY 1")], "currencyEUR",
        {**legend, "xField": "Year", "stacking": "normal", "showValue": "never", "xTickLabelSpacing": 60},
        [override("Year", unit="string"), color("Capital", GREEN), color("Interest", PURPLE), color("Insurance and fees", GREY)], decimals=0,
        custom={"fillOpacity": 80}, desc="Early on, a larger share goes to interest: that is why extra payments save more the sooner they are made."),

    row("Simulator: what if we paid more? (type in the boxes at the top)", 19),
    stat("New end date", 0, 20, 4, summary("to_char(end_simulated, 'DD/MM/YYYY')"), "string", BLUE, "Last instalment with the simulated payments."),
    stat("Sooner by", 4, 20, 4, summary("CASE WHEN months_gained = 0 THEN 'same end' ELSE concat_ws(' ', "
         "CASE WHEN months_gained >= 12 THEN months_gained / 12 || ' y' END, CASE WHEN months_gained % 12 > 0 THEN months_gained % 12 || ' mo' END) END"),
         "string", GREEN, "Compared with the current pace."),
    stat("Cost avoided", 8, 20, 4, summary(eur("interest_saved + insurance_saved")), "string", GREEN, "Interest and insurance no longer due, before the early-repayment fee."),
    stat("Early-repayment fee", 12, 20, 4, summary(eur("fees")), "string", ORANGE,
         "Estimated from the rule in the loan papers. Paid on top of the amounts typed."),
    stat("Saved in the end", 16, 20, 4, summary(eur("net_saved")), "string", GREEN, "Interest and insurance saved, minus the fee."),
    stat("Then per month", 20, 20, 4, summary(eur("instalment_simulated", cents=True)), "string", BLUE,
         "Instalment without insurance and without the extra monthly amount. It only changes with 'pay less each month'."),
    panel("timeseries", "Still owed: as planned and simulated", 0, 24, 16, 10, [sql(
        f"SELECT due_date::timestamp AS time, CASE scenario WHEN 'planned' THEN '{PLANNED}' ELSE '{SIMULATED}' END AS metric, closing AS value "
        f"FROM gold.loan_simulate({SCENARIO}) ORDER BY 1, 2", fmt="time_series")], "currencyEUR", legend,
        [color(PLANNED, GREY), color(SIMULATED, GREEN)], custom=curve, decimals=0,
        desc="The loan picked in 'Simulate'."),
    panel("table", "Good to know about this scenario", 16, 24, 8, 10, [sql(f"SELECT note AS \"Note\" FROM gold.loan_simulation_notes({SCENARIO})")],
          "short", {**table, "showHeader": False}, [override("Note", custom__cellOptions={"type": "auto", "wrapText": True})]),

    row("Checked against the bank statements", 34),
    panel("table", "Last instalments", 0, 35, 24, 9, [sql(
        f"SELECT to_char(due_date, 'DD/MM/YYYY') AS \"Due\", label AS \"Loan\", {eur('instalment', True)} AS \"Instalment\", {eur('principal', True)} AS \"Capital\", "
        f"{eur('interest', True)} AS \"Interest\", {eur('insurance', True)} AS \"Insurance\", {eur('closing', True)} AS \"Still owed after\", CASE statement_status WHEN 'seen' THEN 'Seen' WHEN 'different' THEN 'Different amount' "
        f"WHEN 'missing' THEN 'Not found' WHEN 'not_covered' THEN 'No statement for that date' ELSE 'Not checked' END AS \"Statement\", "
        f"to_char(statement_date, 'DD/MM/YYYY') AS \"Debited on\", {eur('statement_amount', True)} AS \"Debited\" "
        f"FROM {T} WHERE {LOANS} AND {PAID} ORDER BY due_date DESC, label LIMIT 36")], "short", table,
        right("Instalment", "Capital", "Interest", "Insurance", "Still owed after", "Debited")
        + [override("Statement", custom__cellOptions={"type": "color-text"}, mappings=[{"type": "value", "options": {
            "Seen": {"color": GREEN, "index": 0}, "Different amount": {"color": "red", "index": 1}, "Not found": {"color": "red", "index": 2},
            "No statement for that date": {"color": GREY, "index": 3}, "Not checked": {"color": GREY, "index": 4}}}])],
        desc="The figures above come from the loan terms; this confirms the money really left the account."),
]


def loan_var(name, label, multi):
    q = "SELECT label AS __text, loan AS __value FROM gold.loan ORDER BY months DESC, loan"
    v = {"name": name, "label": label, "type": "query", "datasource": DS, "query": q, "definition": q, "refresh": 1, "sort": 0, "hide": 0,
         "includeAll": multi, "multi": multi}
    if multi:
        v["current"] = {"text": "All", "value": "$__all"}
    return v


def box(name, label):
    return {"name": name, "label": label, "type": "textbox", "query": "", "current": {"text": "", "value": ""}, "hide": 0}


EFFECTS = [("Finish sooner", "shorter"), ("Pay less each month", "lower")]
templating = [loan_var("loans", "Loans shown", True), loan_var("simulated", "Simulate", False)]
for i in range(1, N + 1):
    templating += [box(f"amount{i}", f"Extra payment {i} (€)"), box(f"date{i}", "on (dd/mm/yyyy)")]
templating += [
    box("monthly", "Extra every month (€)"), box("monthly_from", "from (dd/mm/yyyy)"),
    {"name": "effect", "label": "After an extra payment", "type": "custom", "query": ", ".join(f"{t} : {v}" for t, v in EFFECTS),
     "options": [{"text": t, "value": v, "selected": v == "shorter"} for t, v in EFFECTS],
     "current": {"text": EFFECTS[0][0], "value": EFFECTS[0][1]}, "includeAll": False, "multi": False, "hide": 0},
]
dash = {"uid": "finance-loans", "title": "Finance - Loans", "tags": ["finance", "loans"], "timezone": "browser", "schemaVersion": 39, "version": 1,
        "refresh": "", "time": {"from": "now-3y", "to": "now+17y"},
        "description": "What is owed, repaid and still to come on each loan, and a simulator for extra payments. Postgres: gold.loan_schedule.",
        "panels": P, "templating": {"list": templating},
        "annotations": {"list": [{"name": "Today", "datasource": DS, "enable": True, "hide": True, "iconColor": "red",
                                  "target": {"refId": "Anno", "format": "table", "rawQuery": True, "editorMode": "code",
                                             "rawSql": "SELECT now() AS time, 'Today' AS text"}}]}}

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "loans.json"
    json.dump(dash, open(out, "w"), indent=2, ensure_ascii=False)
    print(f"{len(P)} panels -> {out}")
