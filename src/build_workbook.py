#!/usr/bin/env python3
"""Build the P42 Excel workbook (live formulas throughout).

Sheets:
  Scorecard      headline KPIs as live formulas (incl. _xlfn.MAXIFS /
                 _xlfn.MINIFS / _xlfn.AGGREGATE -- post-2007 functions
                 MUST carry the _xlfn. prefix or LibreOffice shows
                 #NAME? / #VALUE!) + the 42-day scorecard table,
                 whose SLA status and rule counts are formulas over
                 Rule Results
  Rule Results   504 rows (42 days x 12 rules); weighted points and
                 status are live formulas
  Rule Catalogue the 12 rules, weights, thresholds, SLAs
  Incidents      13 incidents with severity / status / owner
  Gold Daily     168 gold rows (42 days x 4 categories), profit and
                 margin as formulas
  Method         medallion design, scoring, SLA, incident rules

Run: python3 src/build_workbook.py   (after src/analysis.py)
Output: outputs/dq_workbook_SAMPLE.xlsx
"""
import json
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "dq_warehouse.db"
SUMMARY = ROOT / "outputs" / "dq_summary.json"
OUT = ROOT / "outputs" / "dq_workbook_SAMPLE.xlsx"

HDR_FILL = PatternFill("solid", fgColor="1F4E79")
HDR_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14)
BOLD = Font(bold=True)
MONEY2 = '#,##0.00'
PCT1 = '0.0'
# Rule Results data rows 4..507; Scorecard table rows 20..61.
RR = "4:507"


def header(ws, row, cols):
    for j, c in enumerate(cols, start=1):
        cell = ws.cell(row=row, column=j, value=c)
        cell.font = HDR_FONT
        cell.fill = HDR_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def dt(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M") if text else None


def main():
    for path, step in ((SUMMARY, "src/analysis.py"),
                       (DB, "src/build_pipeline.py + src/analysis.py")):
        if not path.is_file():
            print(f"FAIL: missing {path} - run {step} first",
                  file=sys.stderr)
            raise SystemExit(1)
    s = json.loads(SUMMARY.read_text())
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rules = [dict(r) for r in con.execute(
        "SELECT * FROM dim_dq_rule ORDER BY rule_id")]
    results = [dict(r) for r in con.execute(
        "SELECT * FROM fact_dq_result ORDER BY business_date, rule_id")]
    card = [dict(r) for r in con.execute(
        "SELECT * FROM mart_dq_scorecard ORDER BY business_date")]
    incidents = [dict(r) for r in con.execute(
        "SELECT * FROM fact_incident ORDER BY incident_id")]
    gold = [dict(r) for r in con.execute(
        "SELECT * FROM gold_daily_sales ORDER BY business_date, category")]
    con.close()
    rule_by_id = {r["rule_id"]: r for r in rules}
    n_days = len(card)
    sc_last = 19 + n_days          # scorecard table rows 20..sc_last
    rr_last = 3 + len(results)     # rule results rows 4..rr_last
    inc_last = 3 + max(len(incidents), 1)
    rc_last = 3 + len(rules)
    n_cats = len({g["category"] for g in gold})

    wb = Workbook()

    # ---------- Scorecard ----------
    sc = wb.active
    sc.title = "Scorecard"
    sc["A1"] = ("P42 - Databricks-Style Data Quality Monitoring Pack "
                "(SAMPLE)")
    sc["A1"].font = TITLE_FONT
    sc["A2"] = (f"Swat Valley Traders, Mingora (fictional) - {n_days} days, "
                f"{s['period']['start']} to {s['period']['end']}. Bronze/silver/gold warehouse in "
                "SQLite (Databricks-style design, no real Databricks "
                f"workspace). {len(rules)} weighted DQ rules scored daily; SLA: "
                "score >= 95 met, 90-94.99 at risk, < 90 breached.")
    sc["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    sc.merge_cells("A2:J3")
    header(sc, 4, ["Headline", "Value", "Unit / note"])
    kpis = [
        (f"Average DQ score ({n_days} days)", f"=AVERAGE(E20:E{sc_last})", '0.00',
         "weighted score, 0-100"),
        ("Worst day DQ score",
         f"=_xlfn.MINIFS(E20:E{sc_last},E20:E{sc_last},\">0\")", '0.00',
         f"lowest of the {n_days} days ({s['dq']['worst_day']})"),
        ("Best day DQ score",
         f"=_xlfn.MAXIFS(E20:E{sc_last},E20:E{sc_last},\">0\")", '0.00',
         f"highest of the {n_days} days"),
        ("Days SLA met (score >= 95)",
         f"=COUNTIF(I20:I{sc_last},\"met\")", '0', f"of {n_days} days"),
        ("Days at risk (90-94.99)",
         f"=COUNTIF(I20:I{sc_last},\"at risk\")", '0', f"of {n_days} days"),
        ("Days breached (score < 90)",
         f"=COUNTIF(I20:I{sc_last},\"breached\")", '0', f"of {n_days} days"),
        (f"Rule failures ({len(results)} results)",
         f"=COUNTIF('Rule Results'!H4:H{rr_last},\"fail\")", '0',
         "each one opened an incident"),
        (f"Rule warnings ({len(results)} results)",
         f"=COUNTIF('Rule Results'!H4:H{rr_last},\"warn\")", '0', ""),
        ("Incidents open",
         f"=COUNTIF(Incidents!E4:E{inc_last},\"investigating\")", '0',
         f"of {len(incidents)} incidents"),
        ("Average rule pass rate",
         f"=_xlfn.AGGREGATE(1,6,'Rule Results'!F4:F{rr_last})", '0.00',
         f"% across all {len(results)} rule results (AVERAGE ignoring errors)"),
        (f"Gold revenue ({n_days} days)", f"=SUM(J20:J{sc_last})", MONEY2,
         "PKR, silver/gold revenue"),
        ("Bronze rows received", f"=SUM(B20:B{sc_last})", '#,##0',
         "rows as received, defects included"),
        ("Rows quarantined", f"=SUM(D20:D{sc_last})", '#,##0',
         "rejected to quarantine with a reason"),
    ]
    for i, (label, formula, fmt, note) in enumerate(kpis, start=5):
        sc.cell(row=i, column=1, value=label).font = BOLD
        c = sc.cell(row=i, column=2, value=formula)
        c.number_format = fmt
        sc.cell(row=i, column=3, value=note)
    sc["A18"] = ("Daily scorecard - DQ score, rule counts and SLA "
                 "status are live formulas over Rule Results. Red-flag "
                 "days are the planted-defect days.")
    sc.merge_cells("A18:J18")
    header(sc, 19, ["Date", "Bronze rows", "Silver rows", "Quarantined",
                    "DQ score", "Rules pass", "Rules warn", "Rules fail",
                    "SLA status", "Gold revenue (PKR)"])
    for i, r in enumerate(card, start=20):
        d = date.fromisoformat(r["business_date"])
        sc.cell(row=i, column=1, value=d).number_format = "yyyy-mm-dd"
        sc.cell(row=i, column=2, value=r["bronze_rows"])
        sc.cell(row=i, column=3, value=r["silver_rows"])
        sc.cell(row=i, column=4, value=r["quarantined_rows"])
        sc.cell(row=i, column=5,
                value=f"=SUMIFS('Rule Results'!I4:I{rr_last},"
                      f"'Rule Results'!A4:A{rr_last},A{i})").number_format = '0.00'
        for col, status in ((6, "pass"), (7, "warn"), (8, "fail")):
            sc.cell(row=i, column=col,
                    value=f"=COUNTIFS('Rule Results'!A4:A{rr_last},A{i},"
                          f"'Rule Results'!H4:H{rr_last},\"{status}\")")
        sc.cell(row=i, column=9,
                value=f"=IF(E{i}>=95,\"met\",IF(E{i}>=90,"
                      f"\"at risk\",\"breached\"))")
        sc.cell(row=i, column=10,
                value=r["gold_revenue_pkr"]).number_format = MONEY2
    sc.cell(row=sc_last + 1, column=1, value="TOTAL / AVERAGE").font = BOLD
    for col, letter in ((2, "B"), (3, "C"), (4, "D"), (10, "J")):
        c = sc.cell(row=sc_last + 1, column=col, value=f"=SUM({letter}20:{letter}{sc_last})")
        c.font = BOLD
        c.number_format = MONEY2 if letter == "J" else '#,##0'
    c = sc.cell(row=sc_last + 1, column=5, value=f"=AVERAGE(E20:E{sc_last})")
    c.font = BOLD
    c.number_format = '0.00'
    for col, w in zip("ABCDEFGHIJ",
                      (38, 13, 13, 13, 11, 11, 11, 11, 12, 18)):
        sc.column_dimensions[col].width = w
    sc.freeze_panes = "A20"

    # ---------- Rule Results ----------
    rr = wb.create_sheet("Rule Results")
    rr["A1"] = (f"Rule results - {len(results)} rows ({n_days} days x {len(rules)} rules). Status "
                "and weighted points are live formulas from the pass "
                "rate and the rule thresholds.")
    rr["A1"].font = TITLE_FONT
    header(rr, 3, ["Date", "Rule", "Rule name", "Numerator", "Denominator",
                   "Pass rate %", "Weight", "Status", "Weighted points",
                   "Detail"])
    for i, r in enumerate(results, start=4):
        rule = rule_by_id[r["rule_id"]]
        rr.cell(row=i, column=1,
                value=date.fromisoformat(r["business_date"])
                ).number_format = "yyyy-mm-dd"
        rr.cell(row=i, column=2, value=r["rule_id"]).font = BOLD
        rr.cell(row=i, column=3, value=rule["rule_name"])
        rr.cell(row=i, column=4, value=r["numerator"])
        rr.cell(row=i, column=5, value=r["denominator"])
        rr.cell(row=i, column=6, value=r["pass_rate_pct"]
                ).number_format = '0.00'
        rr.cell(row=i, column=7, value=r["weight"])
        rr.cell(row=i, column=8,
                value=f"=IF(F{i}>={rule['warn_below']},\"pass\","
                      f"IF(F{i}>={rule['fail_below']},\"warn\",\"fail\"))")
        rr.cell(row=i, column=9,
                value=f"=G{i}*F{i}/100").number_format = '0.0000'
        rr.cell(row=i, column=10, value=r["detail"])
    rr.freeze_panes = "A4"
    for col, w in zip("ABCDEFGHIJ",
                      (12, 8, 34, 13, 13, 12, 8, 9, 15, 52)):
        rr.column_dimensions[col].width = w

    # ---------- Rule Catalogue ----------
    rc = wb.create_sheet("Rule Catalogue")
    rc["A1"] = f"DQ rule catalogue - {len(rules)} weighted rules (weights sum to 100)"
    rc["A1"].font = TITLE_FONT
    header(rc, 3, ["Rule", "Rule name", "Dimension", "Layer", "Weight",
                   "Warn below %", "Fail below %", "Definition", "SLA",
                   "Avg pass rate % (formula)", "Fails (formula)"])
    for i, r in enumerate(rules, start=4):
        rc.cell(row=i, column=1, value=r["rule_id"]).font = BOLD
        rc.cell(row=i, column=2, value=r["rule_name"])
        rc.cell(row=i, column=3, value=r["dimension"])
        rc.cell(row=i, column=4, value=r["layer"])
        rc.cell(row=i, column=5, value=r["weight"])
        rc.cell(row=i, column=6, value=r["warn_below"])
        rc.cell(row=i, column=7, value=r["fail_below"])
        rc.cell(row=i, column=8, value=r["definition"])
        rc.cell(row=i, column=9, value=r["sla"])
        rc.cell(row=i, column=10,
                value=f"=AVERAGEIF('Rule Results'!B4:B{rr_last},A{i},"
                      f"'Rule Results'!F4:F{rr_last})").number_format = '0.00'
        rc.cell(row=i, column=11,
                value=f"=COUNTIFS('Rule Results'!B4:B{rr_last},A{i},"
                      f"'Rule Results'!H4:H{rr_last},\"fail\")")
    rc.cell(row=rc_last + 1, column=4, value="TOTAL").font = BOLD
    c = rc.cell(row=rc_last + 1, column=5, value=f"=SUM(E4:E{rc_last})")
    c.font = BOLD
    for col, w in zip("ABCDEFGHIJK",
                      (8, 34, 22, 9, 8, 12, 12, 58, 44, 16, 14)):
        rc.column_dimensions[col].width = w

    # ---------- Incidents ----------
    inc = wb.create_sheet("Incidents")
    inc["A1"] = ("Incident log - one incident per failed rule, with "
                 "severity, SLA due time and owner")
    inc["A1"].font = TITLE_FONT
    header(inc, 3, ["Incident", "Date", "Rule", "Severity", "Status",
                    "Detected", "SLA due", "Resolved", "Owner", "Detail"])
    for i, r in enumerate(incidents, start=4):
        inc.cell(row=i, column=1, value=r["incident_id"]).font = BOLD
        inc.cell(row=i, column=2,
                value=date.fromisoformat(r["business_date"])
                ).number_format = "yyyy-mm-dd"
        inc.cell(row=i, column=3, value=r["rule_id"])
        inc.cell(row=i, column=4, value=r["severity"])
        inc.cell(row=i, column=5, value=r["status"])
        for col, key in ((6, "detected_at"), (7, "sla_due_at"),
                         (8, "resolved_at")):
            v = dt(r[key])
            if v:
                inc.cell(row=i, column=col, value=v
                         ).number_format = "yyyy-mm-dd hh:mm"
        inc.cell(row=i, column=9, value=r["owner"])
        inc.cell(row=i, column=10, value=r["detail"])
    inc.freeze_panes = "A4"
    for col, w in zip("ABCDEFGHIJ",
                      (11, 12, 8, 11, 14, 17, 17, 17, 18, 70)):
        inc.column_dimensions[col].width = w

    # ---------- Gold Daily ----------
    gd = wb.create_sheet("Gold Daily")
    gd["A1"] = (f"Gold daily sales - {len(gold)} rows ({n_days} days x {n_cats} categories) "
                "aggregated from silver. Gross profit and margin are "
                "live formulas.")
    gd["A1"].font = TITLE_FONT
    header(gd, 3, ["Date", "Category", "Orders", "Units",
                   "Revenue (PKR)", "Cost (PKR)", "Gross profit (PKR)",
                   "Margin %"])
    for i, r in enumerate(gold, start=4):
        gd.cell(row=i, column=1,
                value=date.fromisoformat(r["business_date"])
                ).number_format = "yyyy-mm-dd"
        gd.cell(row=i, column=2, value=r["category"])
        gd.cell(row=i, column=3, value=r["orders"])
        gd.cell(row=i, column=4, value=r["units"])
        gd.cell(row=i, column=5, value=r["revenue_pkr"]
                ).number_format = MONEY2
        gd.cell(row=i, column=6, value=r["cost_pkr"]
                ).number_format = MONEY2
        gd.cell(row=i, column=7, value=f"=E{i}-F{i}"
                ).number_format = MONEY2
        gd.cell(row=i, column=8,
                value=f"=IF(E{i}=0,0,100*G{i}/E{i})").number_format = '0.00'
    gd.freeze_panes = "A4"
    for col, w in zip("ABCDEFGH", (12, 16, 10, 10, 16, 16, 18, 10)):
        gd.column_dimensions[col].width = w

    # ---------- Method ----------
    md = wb.create_sheet("Method")
    md["A1"] = "Method & rules (read this before quoting a number)"
    md["A1"].font = TITLE_FONT
    lines = [
        "Medallion design (Databricks-style, on SQLite locally - no real Databricks workspace): bronze = raw orders as received, silver = conformed usable orders, gold = daily sales aggregates. Rejected rows go to quarantine with a reason, never silently dropped.",
        f"{len(rules)} weighted DQ rules (completeness, uniqueness, validity, consistency, referential integrity, freshness, volume drift, gold reconciliation); weights sum to 100. Each rule is scored daily as a pass rate %; the daily DQ score is the weighted sum.",
        "Rule status: pass rate >= warn threshold = pass, >= fail threshold = warn, otherwise fail. Most rules warn below 99% and fail below 95%; freshness warns below 95% / fails below 85%; volume drift warns above 25% drift / fails above 40% (score 100 at <=10% drift, -2 points per extra %).",
        "Volume baseline is the median of previous same-weekday volumes, so a busy Saturday does not false-alarm against a weekday median.",
        "SLA: daily score >= 95 met, 90-94.99 at risk, < 90 breached. A score drop of more than 3 points versus the trailing-7-day average raises a drift alert.",
        "Every failed rule opens an incident: severity critical (<75% pass), high (<90%), medium (otherwise); response SLA 4h / 8h / 24h; detected at the next-day 07:00 monitor run.",
        f"SAMPLE data: Swat Valley Traders is fictional; defects were planted on {sum(1 for r in card if r['rules_fail'])} days so the dips, alerts and incidents can be proven. The design, rules and scoring are real - point them at a real feed the same way.",
    ]
    for i, line in enumerate(lines, start=3):
        c = md.cell(row=i, column=1, value=f"{i - 2}. {line}")
        c.alignment = Alignment(wrap_text=True, vertical="top")
        md.merge_cells(start_row=i, start_column=1, end_row=i, end_column=6)
        md.row_dimensions[i].height = 42
    md.column_dimensions["A"].width = 150

    wb.save(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
