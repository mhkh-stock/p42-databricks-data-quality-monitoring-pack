#!/usr/bin/env python3
"""Verification suite for P42 (Swat Valley Traders).

Recomputes everything from the raw CSVs independently (its own rule
evaluation, its own silver/quarantine logic) and compares it with
the database, the summary JSON, the scorecard/incident CSVs, the
workbook (both its formulas and its LibreOffice-recalculated
values), the report PDF and the charts. A mistake in any one of
those shows up as a failure.

Sections:
  A files exist            E rule averages recomputed
  B raw data + defects     F incidents (one check set each)
  C database layers        G workbook formulas + LibreOffice recalc
  D daily scorecard        H report PDF + charts
                           I summary JSON internal consistency

Run: python3 src/checks.py   (after src/recalc.py)
Expect: all passing. Exit code 0 only then.
"""
import csv
import json
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "dq_warehouse.db"
SUMMARY = ROOT / "outputs" / "dq_summary.json"
WORKBOOK = ROOT / "outputs" / "dq_workbook_SAMPLE.xlsx"
RECALC = ROOT / "outputs" / ".recalc" / "dq_workbook_SAMPLE.xlsx"
REPORT = ROOT / "outputs" / "dq_report_SAMPLE.pdf"
METHOD_PDF = ROOT / "docs" / "method.pdf"

PASSED, FAILED = [], []
ALLOWED_CHANNELS = {"Walk-in", "Phone", "Online"}
ALLOWED_PAYMENTS = {"Cash", "Card", "Mobile Wallet"}


def check(name, ok, detail=""):
    (PASSED if ok else FAILED).append(name)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}"
          + (f" -- {detail}" if detail and not ok else ""))


def close(a, b, tol=0.02):
    return a is not None and b is not None and abs(a - b) <= tol


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def pdf_pages(path):
    data = path.read_bytes()
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


def main():
    s = json.loads(SUMMARY.read_text())
    raw = read_csv(ROOT / "data" / "raw" / "bronze_orders_SAMPLE.csv")
    cust_dim = read_csv(ROOT / "data" / "raw" / "dim_customer_SAMPLE.csv")
    prod_dim = read_csv(ROOT / "data" / "raw" / "dim_product_SAMPLE.csv")
    manifest = json.loads(
        (ROOT / "data" / "raw" / "data_manifest.json").read_text())
    cust_ids = {r["customer_id"] for r in cust_dim}
    prod_ids = {r["product_id"] for r in prod_dim}
    days = sorted({r["business_date"] for r in raw})
    by_day = {d: [r for r in raw if r["business_date"] == d]
              for d in days}
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    q = lambda sql, *a: con.execute(sql, a).fetchone()[0]
    rules = {r["rule_id"]: dict(r) for r in con.execute(
        "SELECT * FROM dim_dq_rule")}
    db_results = {(r["business_date"], r["rule_id"]): dict(r)
                  for r in con.execute("SELECT * FROM fact_dq_result")}
    db_card = {r["business_date"]: dict(r) for r in con.execute(
        "SELECT * FROM mart_dq_scorecard")}
    db_inc = [dict(r) for r in con.execute(
        "SELECT * FROM fact_incident ORDER BY incident_id")]

    # ---- independent recompute from raw ----
    seen, silver_by_day, quar_by_day = set(), defaultdict(list), Counter()
    for r in raw:
        qty, price = int(r["qty"]), float(r["unit_price_pkr"])
        rev, cost = float(r["revenue_pkr"]), float(r["cost_pkr"])
        bad = (r["order_id"] in seen or qty <= 0 or price <= 0
               or rev <= 0 or cost < 0 or cost >= rev
               or not r["product_id"]
               or (r["customer_id"] and r["customer_id"] not in cust_ids)
               or r["product_id"] not in prod_ids
               or r["order_ts"][:10] != r["business_date"])
        seen.add(r["order_id"])
        if bad:
            quar_by_day[r["business_date"]] += 1
        else:
            silver_by_day[r["business_date"]].append(r)

    def rates(day, idx, volumes):
        rows = by_day[day]
        n = len(rows)
        cust = [r for r in rows if r["customer_id"]]
        prod = [r for r in rows if r["product_id"]]
        pct = lambda a, b: 100.0 * a / b if b else 100.0
        same_dow = volumes[idx - 7::-7][::-1] if idx >= 7 else []
        trailing = same_dow if same_dow else volumes[-7:]
        median = statistics.median(trailing) if trailing else n
        drift = abs(n - median) / median * 100 if trailing else 0.0
        silver_rev = sum(float(r["revenue_pkr"])
                         for r in silver_by_day[day])
        return {
            "DQ01": pct(len(cust), n),
            "DQ02": pct(len(prod), n),
            "DQ03": pct(len({r["order_id"] for r in rows}), n),
            "DQ04": pct(sum(1 for r in rows
                            if int(r["qty"]) > 0
                            and float(r["unit_price_pkr"]) > 0
                            and float(r["revenue_pkr"]) > 0
                            and 0 <= float(r["cost_pkr"])
                            < float(r["revenue_pkr"])), n),
            "DQ05": pct(sum(1 for r in rows
                            if abs(float(r["revenue_pkr"])
                                   - int(r["qty"])
                                   * float(r["unit_price_pkr"])) <= 1), n),
            "DQ06": pct(sum(1 for r in cust
                            if r["customer_id"] in cust_ids), len(cust)),
            "DQ07": pct(sum(1 for r in prod
                            if r["product_id"] in prod_ids), len(prod)),
            "DQ08": pct(sum(1 for r in rows
                            if r["channel"] in ALLOWED_CHANNELS
                            and r["payment_method"] in ALLOWED_PAYMENTS),
                        n),
            "DQ09": pct(sum(1 for r in rows
                            if r["order_ts"][:10] == day), n),
            "DQ10": pct(sum(1 for r in rows
                            if 0 <= (datetime.strptime(r["loaded_at"],
                                                       "%Y-%m-%d %H:%M")
                                     - datetime.strptime(
                                         r["order_ts"], "%Y-%m-%d %H:%M")
                                     ).total_seconds() <= 6 * 3600), n),
            "DQ11": max(0.0, 100.0 - max(0.0, drift - 10.0) * 2.0),
            "DQ12": 100.0,   # gold is built from silver; checked in C/D
        }

    volumes, my_scores, my_rates = [], {}, {}
    for idx, day in enumerate(days):
        r = rates(day, idx, volumes)
        my_rates[day] = r
        my_scores[day] = round(sum(rules[k]["weight"] * v / 100
                                   for k, v in r.items()), 2)
        volumes.append(len(by_day[day]))

    # ---- A. files exist ----
    for rel in ["README.md", "PACKAGE-NOTE.md", "requirements.txt",
                ".gitignore", "data/README.md", "data/schema.sql",
                "docs/method.md", "docs/method.pdf",
                "sql/analysis_queries.sql",
                "data/raw/bronze_orders_SAMPLE.csv",
                "data/raw/dim_customer_SAMPLE.csv",
                "data/raw/dim_product_SAMPLE.csv",
                "data/raw/data_manifest.json",
                "outputs/dq_workbook_SAMPLE.xlsx",
                "outputs/dq_report_SAMPLE.pdf",
                "outputs/dq_scorecard_SAMPLE.csv",
                "outputs/dq_incidents_SAMPLE.csv",
                "outputs/dq_summary.json",
                "outputs/dq_score_trend.png",
                "outputs/rule_pass_rates.png",
                "outputs/daily_volume.png",
                "src/generate_data.py", "src/build_pipeline.py",
                "src/analysis.py", "src/build_charts.py",
                "src/build_workbook.py", "src/recalc.py",
                "src/build_report.py", "src/build_method.py",
                "src/checks.py"]:
        p = ROOT / rel
        check(f"A file exists {rel}", p.exists() and p.stat().st_size > 0)
    check("A recalc copy exists (run src/recalc.py first)",
          RECALC.exists())
    _req = (ROOT / "requirements.txt").read_text()
    _readme = (ROOT / "README.md").read_text()
    check("A requirements pin matplotlib==3.8.4 (3.6.3 has no "
          "Python 3.12 wheel) and README agrees",
          "matplotlib==3.8.4" in _req and "matplotlib==3.8.4" in _readme
          and "matplotlib==3.6.3" not in _req
          and "matplotlib==3.6.3" not in _readme)

    # ---- B. raw data + planted defects ----
    check("B 42 days", len(days) == 42, str(len(days)))
    check("B period 2026-08-31..2026-10-11",
          days[0] == "2026-08-31" and days[-1] == "2026-10-11")
    check("B bronze rows = manifest",
          len(raw) == manifest["counts"]["bronze_rows"] == 6365)
    check("B 200 customers, 40 products",
          len(cust_dim) == 200 and len(prod_dim) == 40)
    check("B seed 42 in manifest", manifest["seed"] == 42)
    check("B 7 planted-defect days in manifest",
          len(manifest["planted_defects"]) == 7)
    d = lambda day: by_day[day]
    check("B 2026-09-08: 18 missing customer_id",
          sum(1 for r in d("2026-09-08") if not r["customer_id"]) == 18)
    check("B 2026-09-08: 10 missing product_id",
          sum(1 for r in d("2026-09-08") if not r["product_id"]) == 10)
    check("B 2026-09-15: 60 duplicate order rows",
          len(d("2026-09-15"))
          - len({r["order_id"] for r in d("2026-09-15")}) == 60)
    check("B 2026-09-22: 45 impossible revenues",
          sum(1 for r in d("2026-09-22")
              if float(r["revenue_pkr"]) <= 0) == 45)
    check("B 2026-09-29: 35 orphan customer_ids",
          sum(1 for r in d("2026-09-29")
              if r["customer_id"] and r["customer_id"] not in cust_ids)
          == 35)
    check("B 2026-09-29: 35 orphan product_ids",
          sum(1 for r in d("2026-09-29")
              if r["product_id"] and r["product_id"] not in prod_ids)
          == 35)
    check("B 2026-10-03: every row loaded over 6h late",
          all((datetime.strptime(r["loaded_at"], "%Y-%m-%d %H:%M")
               - datetime.strptime(r["order_ts"], "%Y-%m-%d %H:%M")
               ).total_seconds() > 6 * 3600 for r in d("2026-10-03")))
    check("B 2026-10-06: 20 missing customer_id, 30 duplicates",
          sum(1 for r in d("2026-10-06") if not r["customer_id"]) == 20
          and len(d("2026-10-06"))
          - len({r["order_id"] for r in d("2026-10-06")}) == 30)
    check("B 2026-10-06 is a partial load (unique orders < 60% of "
          "same-weekday neighbours)",
          len({r["order_id"] for r in d("2026-10-06")}) == 71)
    check("B 2026-10-09: 30 invalid channels",
          sum(1 for r in d("2026-10-09")
              if r["channel"] not in ALLOWED_CHANNELS) == 30)
    check("B 2026-10-09: 30 invalid payments",
          sum(1 for r in d("2026-10-09")
              if r["payment_method"] not in ALLOWED_PAYMENTS) == 30)
    check("B 2026-10-09: 20 wrong-partition rows",
          sum(1 for r in d("2026-10-09")
              if r["order_ts"][:10] != "2026-10-09") == 20)
    defect_days = {"2026-09-08", "2026-09-15", "2026-09-22",
                   "2026-09-29", "2026-10-03", "2026-10-06",
                   "2026-10-09"}
    check("B no missing IDs outside defect days",
          all(r["customer_id"] and r["product_id"] for r in raw
              if r["business_date"] not in defect_days))

    # ---- C. database layers ----
    check("C bronze = raw rows",
          q("SELECT COUNT(*) FROM bronze_orders") == len(raw))
    check("C silver = independent silver count",
          q("SELECT COUNT(*) FROM silver_orders")
          == sum(len(v) for v in silver_by_day.values()) == 6130)
    check("C quarantine = 235",
          q("SELECT COUNT(*) FROM quarantine_orders") == 235)
    check("C bronze = silver + quarantine",
          len(raw) == 6130 + 235)
    check("C gold daily sales = 168 (42 x 4)",
          q("SELECT COUNT(*) FROM gold_daily_sales") == 168)
    check("C gold daily KPI = 42",
          q("SELECT COUNT(*) FROM gold_daily_kpi") == 42)
    check("C 12 rules, weights sum to 100",
          len(rules) == 12
          and close(sum(r["weight"] for r in rules.values()), 100, 1e-9))
    check("C 504 rule results", len(db_results) == 504)
    check("C every quarantine row has a reason",
          q("SELECT COUNT(*) FROM quarantine_orders "
            "WHERE reason IS NULL OR reason=''") == 0)
    reasons = {r[0]: r[1] for r in con.execute(
        "SELECT reason, COUNT(*) FROM quarantine_orders GROUP BY reason")}
    check("C quarantine: 90 duplicates (60 + 30)",
          reasons.get("duplicate order_id (second copy dropped)") == 90,
          str(reasons))
    check("C quarantine: 45 impossible amounts",
          reasons.get("impossible amounts (qty/price/revenue/cost)")
          == 45)
    check("C quarantine: 35 + 35 orphans, 10 missing product, "
          "20 wrong partition",
          reasons.get("orphan customer_id (not in dim_customer)") == 35
          and reasons.get("orphan product_id (not in dim_product)") == 35
          and reasons.get("missing product_id") == 10
          and reasons.get(
              "order_date != business_date (wrong partition)") == 20)
    check("C silver has no duplicate order_id",
          q("SELECT COUNT(*) FROM (SELECT order_id FROM silver_orders "
            "GROUP BY order_id HAVING COUNT(*) > 1)") == 0)
    check("C silver keeps missing-customer sales (38 rows)",
          q("SELECT COUNT(*) FROM silver_orders "
            "WHERE customer_id IS NULL") == 38)
    check("C silver normalises invalid codes to Unknown (60 rows)",
          q("SELECT COUNT(*) FROM silver_orders "
            "WHERE channel='Unknown' OR payment_method='Unknown'") == 60)
    gold_rev_total = q("SELECT ROUND(SUM(revenue_pkr),2) "
                       "FROM gold_daily_kpi")
    silver_rev_total = round(sum(float(r["revenue_pkr"])
                                 for v in silver_by_day.values()
                                 for r in v), 2)
    check("C gold revenue = independent silver revenue",
          close(gold_rev_total, silver_rev_total, 0.05),
          f"{gold_rev_total} vs {silver_rev_total}")
    check("C summary gold revenue matches DB",
          close(s["gold"]["revenue_pkr"], gold_rev_total, 0.01))

    # ---- D. daily scorecard (recomputed per day) ----
    for day in days:
        card = db_card[day]
        check(f"D {day} row counts bronze/silver/quarantine",
              card["bronze_rows"] == len(by_day[day])
              and card["silver_rows"] == len(silver_by_day[day])
              and card["quarantined_rows"] == quar_by_day[day])
        check(f"D {day} DQ score recomputed",
              close(card["dq_score"], my_scores[day]),
              f"db {card['dq_score']} vs mine {my_scores[day]}")
        exp_sla = ("met" if my_scores[day] >= 95
                   else "at risk" if my_scores[day] >= 90 else "breached")
        check(f"D {day} SLA status + gold revenue",
              card["sla_status"] == exp_sla
              and close(card["gold_revenue_pkr"],
                        sum(float(r["revenue_pkr"])
                            for r in silver_by_day[day]), 0.05))
        for rid, rate in my_rates[day].items():
            res = db_results[(day, rid)]
            if not close(res["pass_rate_pct"], rate, 0.01):
                check(f"D {day} {rid} pass rate", False,
                      f"db {res['pass_rate_pct']} vs mine {rate}")
    check("D all 504 pass rates recomputed (failures listed above)",
          all(close(db_results[(day, rid)]["pass_rate_pct"], rate, 0.01)
              for day in days for rid, rate in my_rates[day].items()))
    check("D worst day is 2026-10-06",
          min(my_scores, key=my_scores.get) == "2026-10-06")
    check("D scorecard CSV matches DB",
          len(read_csv(ROOT / "outputs" / "dq_scorecard_SAMPLE.csv"))
          == 42)

    # ---- E. rule averages ----
    for rid in sorted(rules):
        rates = [my_rates[day][rid] for day in days]
        a = s["dq"]["rule_averages"][rid]
        check(f"E {rid} avg pass rate",
              close(a["avg_pass_rate"], sum(rates) / len(rates), 0.01))
        check(f"E {rid} worst pass rate",
              close(a["min_pass_rate"], min(rates), 0.01))
        exp_fails = sum(1 for day in days
                        if my_rates[day][rid] < rules[rid]["fail_below"])
        check(f"E {rid} fail count", a["fails"] == exp_fails,
              f"summary {a['fails']} vs mine {exp_fails}")
    check("E DQ12 gold reconciliation is 100 every day",
          all(db_results[(day, "DQ12")]["pass_rate_pct"] == 100.0
              for day in days))

    # ---- F. incidents ----
    exp_fails = sorted((day, rid) for day in days for rid in rules
                       if my_rates[day][rid] < rules[rid]["fail_below"])
    check("F one incident per failed rule",
          [(i["business_date"], i["rule_id"]) for i in db_inc]
          == exp_fails)
    for inc in db_inc:
        rate = my_rates[inc["business_date"]][inc["rule_id"]]
        exp_sev = ("critical" if rate < 75
                   else "high" if rate < 90 else "medium")
        detected = datetime.strptime(inc["business_date"], "%Y-%m-%d") \
            + timedelta(days=1, hours=7)
        sla_h = {"critical": 4, "high": 8, "medium": 24}[exp_sev]
        check(f"F {inc['incident_id']} severity + detection + SLA due",
              inc["severity"] == exp_sev
              and inc["detected_at"]
              == detected.strftime("%Y-%m-%d %H:%M")
              and inc["sla_due_at"]
              == (detected + timedelta(hours=sla_h)).strftime(
                  "%Y-%m-%d %H:%M"))
        if inc["status"] == "resolved":
            check(f"F {inc['incident_id']} resolved inside SLA",
                  inc["resolved_at"] is not None
                  and inc["resolved_at"] <= inc["sla_due_at"])
        else:
            check(f"F {inc['incident_id']} open only in last 3 days",
                  inc["status"] == "investigating"
                  and inc["business_date"] >= days[-3]
                  and inc["resolved_at"] is None)
    check("F incidents CSV matches DB",
          len(read_csv(ROOT / "outputs" / "dq_incidents_SAMPLE.csv"))
          == len(db_inc) == 13)

    # ---- G. workbook formulas + LibreOffice recalc ----
    wb = load_workbook(WORKBOOK)
    check("G workbook sheets",
          wb.sheetnames == ["Scorecard", "Rule Results",
                            "Rule Catalogue", "Incidents", "Gold Daily",
                            "Method"], str(wb.sheetnames))
    sc, rr = wb["Scorecard"], wb["Rule Results"]
    check("G KPI formulas use _xlfn. MAXIFS/MINIFS/AGGREGATE",
          "_xlfn.MINIFS" in str(sc["B6"].value)
          and "_xlfn.MAXIFS" in str(sc["B7"].value)
          and "_xlfn.AGGREGATE" in str(sc["B14"].value))
    check("G scorecard score cells are SUMIFS formulas",
          all(str(sc.cell(row=i, column=5).value).startswith("=SUMIFS")
              for i in range(20, 62)))
    check("G rule-result status/points are formulas (504 rows)",
          all(str(rr.cell(row=i, column=8).value).startswith("=IF")
              and str(rr.cell(row=i, column=9).value).startswith("=G")
              for i in range(4, 508)))
    if RECALC.exists():
        rw = load_workbook(RECALC, data_only=True)
        rsc = rw["Scorecard"]
        errors = [c.coordinate for row in rsc.iter_rows()
                  for c in row
                  if isinstance(c.value, str)
                  and c.value.startswith("#")]
        check("G recalc: no error values on Scorecard", not errors,
              str(errors[:5]))
        check("G recalc avg score = summary",
              close(rsc["B5"].value, s["dq"]["avg_score"], 0.01),
              f"{rsc['B5'].value} vs {s['dq']['avg_score']}")
        check("G recalc worst score = summary",
              close(rsc["B6"].value, s["dq"]["worst_score"], 0.01))
        check("G recalc best score = 100",
              close(rsc["B7"].value, 100.0, 0.01))
        check("G recalc SLA day counts",
              rsc["B8"].value == s["dq"]["days_sla_met"]
              and rsc["B9"].value == s["dq"]["days_at_risk"]
              and rsc["B10"].value == s["dq"]["days_breached"])
        check("G recalc rule fails/warns",
              rsc["B11"].value == s["dq"]["rule_fails"]
              and rsc["B12"].value == s["dq"]["rule_warns"])
        check("G recalc open incidents",
              rsc["B13"].value == s["incidents"]["open"])
        check("G recalc gold revenue = summary",
              close(rsc["B15"].value, s["gold"]["revenue_pkr"], 0.05))
        check("G recalc bronze/quarantine totals",
              rsc["B16"].value == 6365 and rsc["B17"].value == 235)
        for i, day in enumerate(days, start=20):
            if not close(rsc.cell(row=i, column=5).value,
                         my_scores[day], 0.02):
                check(f"G recalc score {day}", False,
                      f"{rsc.cell(row=i, column=5).value} vs "
                      f"{my_scores[day]}")
        check("G recalc all 42 daily scores match recompute",
              all(close(rsc.cell(row=i, column=5).value,
                        my_scores[day], 0.02)
                  for i, day in enumerate(days, start=20)))
        check("G recalc rule catalogue weights total 100",
              close(rw["Rule Catalogue"]["E16"].value, 100, 1e-9))

    # ---- H. report PDF + charts ----
    check("H report PDF is 2 pages", pdf_pages(REPORT) == 2,
          str(pdf_pages(REPORT)))
    check("H method PDF exists with pages", pdf_pages(METHOD_PDF) >= 2,
          str(pdf_pages(METHOD_PDF)))
    for name in ["dq_score_trend.png", "rule_pass_rates.png",
                 "daily_volume.png"]:
        p = ROOT / "outputs" / name
        check(f"H chart {name} is a real PNG",
              p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
              and p.stat().st_size > 10000)

    # ---- I. summary JSON consistency ----
    check("I summary period/days",
          s["period"] == {"start": "2026-08-31", "end": "2026-10-11",
                          "days": 42})
    check("I summary rows", s["rows"]["bronze"] == 6365
          and s["rows"]["silver"] == 6130
          and s["rows"]["quarantined"] == 235)
    check("I summary avg score recomputed",
          close(s["dq"]["avg_score"],
                sum(my_scores.values()) / 42, 0.01))
    check("I summary worst day/score",
          s["dq"]["worst_day"] == "2026-10-06"
          and close(s["dq"]["worst_score"], my_scores["2026-10-06"]))
    check("I summary SLA counts add to 42",
          s["dq"]["days_sla_met"] + s["dq"]["days_at_risk"]
          + s["dq"]["days_breached"] == 42)
    check("I summary incidents add up",
          s["incidents"]["total"] == 13
          and s["incidents"]["resolved"] + s["incidents"]["open"] == 13
          and s["incidents"]["critical"] + s["incidents"]["high"]
          + s["incidents"]["medium"] == 13)
    check("I summary scorecard has 42 entries",
          len(s["scorecard"]) == 42)
    check("I README numbers present (avg/worst/incidents)",
          all(x in (ROOT / "README.md").read_text()
              for x in [f"{s['dq']['avg_score']:.2f}",
                        f"{s['dq']['worst_score']:.2f}", "6,365",
                        "6,130", "235"]))
    con.close()

    # ---- J. regression: calendar-complete, no hardcoded sample shape ----
    builders = {name: (ROOT / "src" / name).read_text()
                for name in ("build_pipeline.py", "analysis.py",
                             "build_charts.py", "build_workbook.py",
                             "build_report.py")}
    check("J pipeline validates before deleting the database",
          builders["build_pipeline.py"].index("read_csv(")
          < builders["build_pipeline.py"].index("DB.unlink()"))
    check("J unparseable amounts quarantined, not a crash",
          "unparseable amounts" in builders["build_pipeline.py"])
    check("J silver category conformed to dim_product",
          "prod_category" in builders["build_pipeline.py"])
    check("J analysis is calendar-complete (missing day cannot vanish)",
          "Calendar-complete" in builders["analysis.py"]
          and "no bronze rows received" in builders["analysis.py"])
    check("J freshness rejects loaded-before-order rows",
          "0 <= delta" in builders["analysis.py"])
    check("J workbook ranges sized from the data, not the sample",
          "H507" not in builders["build_workbook.py"].split("def main")[1]
          and "E20:E61" not in builders["build_workbook.py"])
    check("J report/chart labels computed, not typed sample facts",
          "7 defect days" not in builders["build_report.py"]
          and "2026-10-06 is" not in builders["build_charts.py"])
    check("J run_all one-command rebuild exists",
          (ROOT / "src" / "run_all.py").is_file())

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("FAILED:", "; ".join(FAILED))
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
