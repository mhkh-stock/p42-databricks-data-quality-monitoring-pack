#!/usr/bin/env python3
"""Build the 2-page DQ monitoring report PDF (P42).

Page 1: headline scorecard, SLA record, worst days.
Page 2: rule catalogue performance + incident log.
Every number is read from outputs/dq_summary.json / the DB -- none
is typed here.

Run: python3 src/build_report.py   (after src/analysis.py)
Output: outputs/dq_report_SAMPLE.pdf
"""
import json
import sqlite3
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                Table, TableStyle, PageBreak, Image)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "dq_warehouse.db"
OUT = ROOT / "outputs" / "dq_report_SAMPLE.pdf"
NAVY = colors.HexColor("#1F4E79")


def money(v):
    return f"PKR {v:,.0f}"


def styled(data, widths, fontsize=8):
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), fontsize),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B0B0B0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#EAF0F7")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def main():
    for path, step in ((ROOT / "outputs" / "dq_summary.json",
                        "src/analysis.py"),
                       (DB, "src/build_pipeline.py + src/analysis.py"),
                       (ROOT / "outputs" / "dq_score_trend.png",
                        "src/build_charts.py")):
        if not path.is_file():
            print(f"FAIL: missing {path} - run {step} first",
                  file=sys.stderr)
            raise SystemExit(1)
    s = json.loads((ROOT / "outputs" / "dq_summary.json").read_text())
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    incidents = [dict(r) for r in con.execute(
        "SELECT * FROM fact_incident ORDER BY incident_id")]
    rules = [dict(r) for r in con.execute(
        "SELECT * FROM dim_dq_rule ORDER BY rule_id")]
    con.close()
    dq, inc, gold, rows = s["dq"], s["incidents"], s["gold"], s["rows"]

    styles = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=styles["Title"], fontSize=17,
                           textColor=NAVY, spaceAfter=2 * mm)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12,
                        textColor=NAVY, spaceBefore=3 * mm,
                        spaceAfter=2 * mm)
    body = ParagraphStyle("b", parent=styles["BodyText"], fontSize=9.5,
                          leading=13.5)
    small = ParagraphStyle("s", parent=body, fontSize=8,
                           textColor=colors.HexColor("#555555"))

    doc = SimpleDocTemplate(str(OUT), pagesize=A4,
                            leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title="P42 DQ Monitoring Report (SAMPLE)",
                            author="Muhammad Hashir")
    story = [
        Paragraph("Data Quality Monitoring Report (SAMPLE)", title),
        Paragraph(
            f"Swat Valley Traders, Mingora (fictional) &middot; "
            f"{s['period']['start']} to {s['period']['end']} "
            f"({s['period']['days']} days) &middot; bronze/silver/gold "
            f"warehouse in SQLite, Databricks-style design (no real "
            f"Databricks workspace) &middot; {dq['rules']} weighted DQ rules "
            f"scored daily.", body),
        Spacer(1, 3 * mm),
        Paragraph(
            f"<b>Headline:</b> average DQ score <b>{dq['avg_score']:.2f}"
            f"</b> over {s['period']['days']} days; SLA met on "
            f"<b>{dq['days_sla_met']}</b> days, at risk on "
            f"<b>{dq['days_at_risk']}</b>, breached on "
            f"<b>{dq['days_breached']}</b>. Worst day "
            f"<b>{dq['worst_day']}</b> scored <b>{dq['worst_score']:.2f}"
            f"</b>. "
            f"{dq['rule_fails']} rule failures opened {inc['total']} "
            f"incidents ({inc['resolved']} resolved, {inc['open']} "
            f"still investigating); {len(dq['drift_alerts'])} score-drop "
            f"drift alerts fired. The warehouse carried "
            f"{rows['bronze']:,} bronze rows, kept {rows['silver']:,} "
            f"in silver, quarantined {rows['quarantined']} with a "
            f"reason, and gold revenue was {money(gold['revenue_pkr'])} "
            f"({gold['orders']:,} orders, {gold['margin_pct']:.1f}% "
            f"margin).", body),
        Paragraph("SLA record", h2),
        styled([["Measure", "Result"],
                ["Average DQ score", f"{dq['avg_score']:.2f} / 100"],
                ["Perfect-score days (100.00)", str(dq["perfect_days"])],
                ["Days SLA met (>= 95)", str(dq["days_sla_met"])],
                ["Days at risk (90-94.99)", str(dq["days_at_risk"])],
                ["Days breached (< 90)", str(dq["days_breached"])],
                ["Rule results evaluated",
                 f"{dq['rule_results']} ({s['period']['days']} days x {dq['rules']} rules)"],
                ["Rule failures / warnings",
                 f"{dq['rule_fails']} / {dq['rule_warns']}"],
                ["Drift alerts (score drop > 3 vs trailing 7d)",
                 str(len(dq["drift_alerts"]))],
                ["Incidents (resolved / open)",
                 f"{inc['total']} ({inc['resolved']} / {inc['open']})"],
                ["Mean time to resolve (resolved incidents)",
                 f"{inc['mttr_hours_resolved']:.1f} hours"]],
               [95 * mm, 70 * mm]),
        Paragraph(f"The {sum(1 for r in s['scorecard'] if r['rules_fail'])} defect days (days with a failed rule)", h2),
    ]
    defect_days = [r for r in s["scorecard"] if r["rules_fail"]]
    data = [["Date", "Bronze", "Silver", "Quarantined", "DQ score",
             "Fails", "SLA"]]
    for r in defect_days:
        data.append([r["date"], f"{r['bronze_rows']:,}",
                     f"{r['silver_rows']:,}",
                     str(r["quarantined_rows"]),
                     f"{r['dq_score']:.2f}", str(r["rules_fail"]),
                     r["sla_status"]])
    story += [styled(data, [28 * mm, 22 * mm, 22 * mm, 28 * mm,
                            24 * mm, 16 * mm, 25 * mm]),
              Spacer(1, 3 * mm),
              Image(str(ROOT / "outputs" / "dq_score_trend.png"),
                    width=158 * mm, height=66 * mm),
              PageBreak(),
              Paragraph(f"Rule performance ({s['period']['days']} days)", h2)]
    data = [["Rule", "Name", "Weight", "Avg pass %", "Worst %",
             "Fails"]]
    for r in rules:
        a = dq["rule_averages"][r["rule_id"]]
        data.append([r["rule_id"], r["rule_name"], f"{r['weight']:.0f}",
                     f"{a['avg_pass_rate']:.2f}",
                     f"{a['min_pass_rate']:.2f}", str(a["fails"])])
    story += [styled(data, [16 * mm, 62 * mm, 18 * mm, 26 * mm,
                            22 * mm, 16 * mm]),
              Paragraph("Incident log", h2)]
    data = [["Incident", "Date", "Rule", "Severity", "Status",
             "Owner"]]
    for i in incidents:
        data.append([i["incident_id"], i["business_date"], i["rule_id"],
                     i["severity"], i["status"], i["owner"]])
    story += [styled(data, [24 * mm, 28 * mm, 16 * mm, 26 * mm,
                            32 * mm, 39 * mm]),
              Spacer(1, 4 * mm),
              Paragraph(
                  f"What to do next on a real feed: keep the same {dq['rules']} "
                  "rules and thresholds for the first month, review "
                  "every incident weekly, and only then tune weights "
                  "or thresholds -- a threshold tuned before the first "
                  "incident is a guess. Quarantined rows are never "
                  "deleted: fix the source, replay the partition, and "
                  "the score recovers on its own.", body),
              Spacer(1, 3 * mm),
              Paragraph(
                  "SAMPLE delivery on synthetic data. Swat Valley "
                  f"Traders is fictional and defects were planted on "
                  f"{len(defect_days)} days so the dips, alerts and "
                  "incidents can be "
                  "proven. The medallion design, rule catalogue, "
                  "scoring and incident workflow are the real "
                  "deliverable; they run on SQLite here and port to a "
                  "real Databricks workspace table-for-table.", small)]
    doc.build(story)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
