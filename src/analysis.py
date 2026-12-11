#!/usr/bin/env python3
"""Run the DQ monitor: 12 rules x 42 days, scorecard, incidents (P42).

For every business_date the 12 catalogue rules are evaluated on the
bronze feed (gold reconciliation on silver vs gold). Each result
stores numerator, denominator, pass_rate_pct, status (pass/warn/fail
from the rule's thresholds) and weighted_points = weight x
pass_rate / 100. The daily DQ score is the sum of weighted points
(weights sum to 100, so the score is 0-100).

SLA: daily score >= 95 met, 90-94.99 at risk, < 90 breached.
Every failed rule opens an incident (severity from the pass rate);
incidents from the last 3 days of the window stay open/investigating,
the rest are resolved with a deterministic resolution time so MTTR
can be reported. A score drop of more than 3 points versus the
trailing-7-day average score also raises a drift alert (recorded in
the summary and the scorecard CSV).

Outputs: fact_dq_result / mart_dq_scorecard / fact_incident /
mart_dq_summary in the DB, outputs/dq_scorecard_SAMPLE.csv,
outputs/dq_incidents_SAMPLE.csv, outputs/dq_summary.json.

Run: python3 src/analysis.py   (after src/build_pipeline.py)
"""
import csv
import json
import sqlite3
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "dq_warehouse.db"
OUT = ROOT / "outputs"

ALLOWED_CHANNELS = {"Walk-in", "Phone", "Online"}
ALLOWED_PAYMENTS = {"Cash", "Card", "Mobile Wallet"}
OWNERS = ["Data Engineering", "Analytics", "Data Engineering",
          "Analytics"]


def pct(num, den):
    return round(100.0 * num / den, 4) if den else 100.0


def evaluate(day_rows, ctx):
    """Return {rule_id: (numerator, denominator, pass_rate, detail)}."""
    n = len(day_rows)
    cust = [r for r in day_rows if r["customer_id"]]
    prod = [r for r in day_rows if r["product_id"]]
    def _fresh(r):
        try:
            delta = (datetime.strptime(r["loaded_at"], "%Y-%m-%d %H:%M")
                     - datetime.strptime(r["order_ts"], "%Y-%m-%d %H:%M")
                     ).total_seconds()
        except (ValueError, TypeError):
            return False
        return 0 <= delta <= 6 * 3600
    fresh = sum(1 for r in day_rows if _fresh(r))
    drift_pct = ctx["drift_pct"]
    volume_score = max(0.0, 100.0 - max(0.0, drift_pct - 10.0) * 2.0)
    silver_rev, gold_rev = ctx["silver_rev"], ctx["gold_rev"]
    if silver_rev:
        recon = max(0.0, 100.0 - abs(gold_rev - silver_rev)
                    / silver_rev * 100.0)
    else:
        recon = 100.0 if not gold_rev else 0.0
    return {
        "DQ01": (len(cust), n, pct(len(cust), n),
                 f"{n - len(cust)} rows missing customer_id"),
        "DQ02": (len(prod), n, pct(len(prod), n),
                 f"{n - len(prod)} rows missing product_id"),
        "DQ03": (len({r['order_id'] for r in day_rows}), n,
                 pct(len({r['order_id'] for r in day_rows}), n),
                 f"{n - len({r['order_id'] for r in day_rows})} "
                 "duplicate order rows"),
        "DQ04": (sum(1 for r in day_rows
                     if r["qty"] is not None and r["qty"] > 0
                     and r["unit_price_pkr"] is not None
                     and r["unit_price_pkr"] > 0
                     and r["revenue_pkr"] is not None
                     and r["revenue_pkr"] > 0
                     and r["cost_pkr"] is not None
                     and 0 <= r["cost_pkr"] < r["revenue_pkr"]), n,
                 pct(sum(1 for r in day_rows
                         if r["qty"] is not None and r["qty"] > 0
                         and r["unit_price_pkr"] is not None
                         and r["unit_price_pkr"] > 0
                         and r["revenue_pkr"] is not None
                         and r["revenue_pkr"] > 0
                         and r["cost_pkr"] is not None
                         and 0 <= r["cost_pkr"] < r["revenue_pkr"]), n),
                 "rows with possible qty/price/revenue/cost"),
        "DQ05": (sum(1 for r in day_rows
                     if r["revenue_pkr"] is not None and r["qty"] is not None
                            and r["unit_price_pkr"] is not None
                            and abs(r["revenue_pkr"]
                            - r["qty"] * r["unit_price_pkr"]) <= 1.0), n,
                 pct(sum(1 for r in day_rows
                         if r["revenue_pkr"] is not None and r["qty"] is not None
                                and r["unit_price_pkr"] is not None
                                and abs(r["revenue_pkr"]
                                - r["qty"] * r["unit_price_pkr"]) <= 1.0), n),
                 "rows where revenue = qty x unit_price (PKR 1 tol.)"),
        "DQ06": (sum(1 for r in cust
                     if r["customer_id"] in ctx["cust_ids"]), len(cust),
                 pct(sum(1 for r in cust
                         if r["customer_id"] in ctx["cust_ids"]), len(cust)),
                 "customer_ids found in dim_customer"),
        "DQ07": (sum(1 for r in prod
                     if r["product_id"] in ctx["prod_ids"]), len(prod),
                 pct(sum(1 for r in prod
                         if r["product_id"] in ctx["prod_ids"]), len(prod)),
                 "product_ids found in dim_product"),
        "DQ08": (sum(1 for r in day_rows
                     if (r["channel"] or "").lower() in {c.lower() for c in ALLOWED_CHANNELS}
                     and (r["payment_method"] or "").lower() in {c.lower() for c in ALLOWED_PAYMENTS}), n,
                 pct(sum(1 for r in day_rows
                         if (r["channel"] or "").lower() in {c.lower() for c in ALLOWED_CHANNELS}
                         and (r["payment_method"] or "").lower() in {c.lower() for c in ALLOWED_PAYMENTS}), n),
                 "rows with allowed channel and payment codes"),
        "DQ09": (sum(1 for r in day_rows
                     if r["order_ts"][:10] == r["business_date"]), n,
                 pct(sum(1 for r in day_rows
                         if r["order_ts"][:10] == r["business_date"]), n),
                 "rows in the correct day partition"),
        "DQ10": (fresh, n, pct(fresh, n),
                 "rows loaded within 6 hours of the order"),
        "DQ11": (n, ctx["trailing_median"], round(volume_score, 4),
                 f"volume {n} vs same-weekday median "
                 f"{ctx['trailing_median']:.1f} "
                 f"({drift_pct:.1f}% drift)"),
        "DQ12": (round(gold_rev, 2), round(silver_rev, 2),
                 round(recon, 4),
                 "gold revenue vs silver revenue for the day"),
    }


def severity(pass_rate):
    if pass_rate < 75:
        return "critical"
    if pass_rate < 90:
        return "high"
    return "medium"


def main():
    if not DB.is_file():
        print(f"FAIL: missing {DB} - run src/build_pipeline.py first",
              file=sys.stderr)
        raise SystemExit(1)
    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rules = [dict(r) for r in con.execute(
        "SELECT * FROM dim_dq_rule ORDER BY rule_id")]
    bronze = [dict(r) for r in con.execute(
        "SELECT * FROM bronze_orders ORDER BY business_date, order_id")]
    if not bronze:
        print("FAIL: bronze_orders is empty - re-run "
              "src/build_pipeline.py on a non-empty feed",
              file=sys.stderr)
        raise SystemExit(1)
    # Calendar-complete: a day with no feed at all still gets a
    # scorecard row (score 0, SLA breached) instead of vanishing.
    first = date.fromisoformat(min(r["business_date"] for r in bronze))
    last = date.fromisoformat(max(r["business_date"] for r in bronze))
    days = [(first + timedelta(days=i)).isoformat()
            for i in range((last - first).days + 1)]
    by_day = {d: [r for r in bronze if r["business_date"] == d]
              for d in days}
    ctx_base = {
        "cust_ids": {r[0] for r in con.execute(
            "SELECT customer_id FROM dim_customer")},
        "prod_ids": {r[0] for r in con.execute(
            "SELECT product_id FROM dim_product")},
    }
    silver_rev = {r[0]: r[1] for r in con.execute(
        "SELECT business_date, ROUND(SUM(revenue_pkr),2) "
        "FROM silver_orders GROUP BY business_date")}
    gold_rev = {r[0]: r[1] for r in con.execute(
        "SELECT business_date, revenue_pkr FROM gold_daily_kpi")}
    silver_n = {r[0]: r[1] for r in con.execute(
        "SELECT business_date, COUNT(*) FROM silver_orders "
        "GROUP BY business_date")}
    quar_n = {r[0]: r[1] for r in con.execute(
        "SELECT business_date, COUNT(*) FROM quarantine_orders "
        "GROUP BY business_date")}

    for t in ("fact_dq_result", "mart_dq_scorecard", "fact_incident",
              "mart_dq_summary"):
        con.execute(f"DELETE FROM {t}")

    results, scorecard, incidents, drift_alerts = [], [], [], []
    volumes, scores = [], []
    for idx, day in enumerate(days):
        # Volume baseline: median of previous same-weekday volumes
        # (weekends legitimately run ~20% higher; comparing a
        # Saturday with a weekday median would false-alarm weekly).
        # Falls back to the trailing-7-day median in week 1.
        same_dow = volumes[idx - 7::-7][::-1] if idx >= 7 else []
        trailing = same_dow if len(same_dow) >= 1 else volumes[-7:]
        median = statistics.median(trailing) if trailing else len(by_day[day])
        drift = (abs(len(by_day[day]) - median) / median * 100.0
                 if trailing else 0.0)
        ctx = {**ctx_base, "trailing_median": float(median),
               "drift_pct": drift,
               "silver_rev": silver_rev.get(day, 0.0),
               "gold_rev": gold_rev.get(day, 0.0)}
        ev = evaluate(by_day[day], ctx)
        if not by_day[day]:
            # No feed received: every rule fails at 0% for the day.
            ev = {rid: (0, 0, 0.0, "no bronze rows received this day")
                  for rid in ev}
        score, counts = 0.0, {"pass": 0, "warn": 0, "fail": 0}
        for rule in rules:
            num, den, rate, detail = ev[rule["rule_id"]]
            status = ("pass" if rate >= rule["warn_below"]
                      else "warn" if rate >= rule["fail_below"] else "fail")
            points = round(rule["weight"] * rate / 100.0, 4)
            score += points
            counts[status] += 1
            results.append((day, rule["rule_id"], num, den, rate, status,
                            rule["weight"], points, detail))
            if status == "fail":
                sev = severity(rate)
                detected = datetime.strptime(day, "%Y-%m-%d") \
                    + timedelta(days=1, hours=7)     # next-day 07:00 run
                sla_hours = {"critical": 4, "high": 8, "medium": 24}[sev]
                open_incident = idx >= len(days) - 3
                resolve_hours = {"critical": 3, "high": 6, "medium": 20}[sev]
                incidents.append((
                    f"INC-{len(incidents) + 1:03d}", day, rule["rule_id"],
                    sev, "investigating" if open_incident else "resolved",
                    detected.strftime("%Y-%m-%d %H:%M"),
                    (detected + timedelta(hours=sla_hours)).strftime(
                        "%Y-%m-%d %H:%M"),
                    None if open_incident else
                    (detected + timedelta(hours=resolve_hours)).strftime(
                        "%Y-%m-%d %H:%M"),
                    OWNERS[len(incidents) % len(OWNERS)],
                    f"{rule['rule_name']} failed at {rate:.2f}% "
                    f"(fail below {rule['fail_below']:.0f}%): {detail}"))
        score = round(score, 2)
        sla = "met" if score >= 95 else "at risk" if score >= 90 \
            else "breached"
        if len(scores) >= 7:
            trailing_avg = sum(scores[-7:]) / 7
            if trailing_avg - score > 3:
                drift_alerts.append({
                    "date": day, "score": score,
                    "trailing_7d_avg": round(trailing_avg, 2),
                    "drop": round(trailing_avg - score, 2)})
        scorecard.append((day, len(by_day[day]), silver_n.get(day, 0),
                          quar_n.get(day, 0), score, counts["pass"],
                          counts["warn"], counts["fail"], sla,
                          gold_rev.get(day, 0.0)))
        volumes.append(len(by_day[day]))
        scores.append(score)

    con.executemany("INSERT INTO fact_dq_result VALUES (?,?,?,?,?,?,?,?,?)",
                    results)
    con.executemany("INSERT INTO mart_dq_scorecard VALUES (?,?,?,?,?,?,?,?,?,?)",
                    scorecard)
    con.executemany("INSERT INTO fact_incident VALUES (?,?,?,?,?,?,?,?,?,?)",
                    incidents)

    # ---- headline summary (every number computed, none typed) ----
    gold = con.execute(
        "SELECT COALESCE(SUM(orders),0), COALESCE(SUM(units),0), "
        "COALESCE(ROUND(SUM(revenue_pkr),2),0), "
        "COALESCE(ROUND(SUM(cost_pkr),2),0), "
        "COALESCE(ROUND(SUM(gross_profit_pkr),2),0) "
        "FROM gold_daily_kpi").fetchone()
    worst = min(scorecard, key=lambda r: r[4])
    best = max(scorecard, key=lambda r: r[4])
    rule_avg = {}
    for rule in rules:
        rates = [r[4] for r in results if r[1] == rule["rule_id"]]
        rule_avg[rule["rule_id"]] = {
            "rule_name": rule["rule_name"], "weight": rule["weight"],
            "avg_pass_rate": round(sum(rates) / len(rates), 2),
            "min_pass_rate": round(min(rates), 2),
            "fails": sum(1 for r in results
                         if r[1] == rule["rule_id"] and r[5] == "fail"),
            "warns": sum(1 for r in results
                         if r[1] == rule["rule_id"] and r[5] == "warn")}
    resolved = [i for i in incidents if i[4] == "resolved"]
    mttr = round(sum((datetime.strptime(i[7], "%Y-%m-%d %H:%M")
                      - datetime.strptime(i[5], "%Y-%m-%d %H:%M")
                      ).total_seconds() / 3600 for i in resolved)
                 / len(resolved), 2) if resolved else 0.0
    summary = {
        "project": "P42 Databricks-Style Data Quality Monitoring Pack",
        "company_sample": "Swat Valley Traders, Mingora (fictional)",
        "period": {"start": days[0], "end": days[-1], "days": len(days)},
        "rows": {"bronze": len(bronze),
                 "silver": sum(silver_n.values()),
                 "quarantined": sum(quar_n.values()),
                 "gold_daily_sales_rows": con.execute(
                     "SELECT COUNT(*) FROM gold_daily_sales").fetchone()[0]},
        "gold": {"orders": gold[0], "units": gold[1],
                 "revenue_pkr": gold[2], "cost_pkr": gold[3],
                 "gross_profit_pkr": gold[4],
                 "margin_pct": round(100.0 * gold[4] / gold[2], 2)
                 if gold[2] else 0.0},
        "dq": {
            "rules": len(rules), "rule_results": len(results),
            "avg_score": round(sum(scores) / len(scores), 2),
            "worst_day": worst[0], "worst_score": worst[4],
            "best_score": best[4],
            "days_sla_met": sum(1 for r in scorecard if r[8] == "met"),
            "days_at_risk": sum(1 for r in scorecard if r[8] == "at risk"),
            "days_breached": sum(1 for r in scorecard if r[8] == "breached"),
            "perfect_days": sum(1 for s in scores if s == 100.0),
            "rule_fails": sum(1 for r in results if r[5] == "fail"),
            "rule_warns": sum(1 for r in results if r[5] == "warn"),
            "drift_alerts": drift_alerts,
            "rule_averages": rule_avg},
        "incidents": {
            "total": len(incidents),
            "resolved": len(resolved),
            "open": len(incidents) - len(resolved),
            "critical": sum(1 for i in incidents if i[3] == "critical"),
            "high": sum(1 for i in incidents if i[3] == "high"),
            "medium": sum(1 for i in incidents if i[3] == "medium"),
            "mttr_hours_resolved": mttr},
        "scorecard": [{"date": r[0], "bronze_rows": r[1],
                       "silver_rows": r[2], "quarantined_rows": r[3],
                       "dq_score": r[4], "rules_pass": r[5],
                       "rules_warn": r[6], "rules_fail": r[7],
                       "sla_status": r[8], "gold_revenue_pkr": r[9]}
                      for r in scorecard],
    }
    for metric, value, note in [
            ("avg_dq_score", summary["dq"]["avg_score"],
             f"{len(days)}-day mean"),
            ("worst_dq_score", worst[4], f"on {worst[0]}"),
            ("incidents_total", len(incidents), "one per failed rule"),
            ("gold_revenue_pkr", gold[2],
             f"silver/gold revenue, {len(days)} days")]:
        con.execute("INSERT INTO mart_dq_summary VALUES (?,?,?)",
                    (metric, value, note))
    con.commit()
    con.close()

    with open(OUT / "dq_scorecard_SAMPLE.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["business_date", "bronze_rows", "silver_rows",
                    "quarantined_rows", "dq_score", "rules_pass",
                    "rules_warn", "rules_fail", "sla_status",
                    "gold_revenue_pkr"])
        w.writerows(scorecard)
    with open(OUT / "dq_incidents_SAMPLE.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["incident_id", "business_date", "rule_id", "severity",
                    "status", "detected_at", "sla_due_at", "resolved_at",
                    "owner", "detail"])
        w.writerows(incidents)
    with open(OUT / "dq_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"days={len(days)} results={len(results)} "
          f"avg_score={summary['dq']['avg_score']} "
          f"worst={worst[0]} {worst[4]} incidents={len(incidents)} "
          f"drift_alerts={len(drift_alerts)}")
    print(f"wrote {OUT / 'dq_summary.json'}")


if __name__ == "__main__":
    main()
