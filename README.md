# P42 — Databricks-Style Data Quality Monitoring Pack: know the day your data broke, not the month after

**Client (SAMPLE):** Swat Valley Traders, Mingora — fictional
retail/wholesale shop · **Period:** Mon 2026-08-31 → Sun 2026-10-11,
42 days · **Warehouse:** bronze/silver/gold in SQLite ·
**Rules:** 12 weighted DQ rules scored daily · **Status: SAMPLE
delivery on DEMO data**
**Tools:** Python · SQL (SQLite) · Excel (live formulas) · reportlab
**Deliverable:** `outputs/dq_report_SAMPLE.pdf` +
`outputs/dq_workbook_SAMPLE.xlsx` + the daily scorecard and incident
log — an ongoing monitor with an SLA, not a one-off cleaning job

> ⚠️ **What this is and is not.** Swat Valley Traders is a fictional
> shop and the 6,365 bronze rows are demo data, generated to show
> the method. No real business is involved, and this is **not** a
> real Databricks deployment: it is a Databricks-STYLE design
> (medallion layers, expectations-style rules, SLA scorecard) built
> on SQLite locally, so the whole thing runs on any laptop. The
> tables, rules and scoring port to a real Databricks workspace
> table-for-table, but nothing here ran on Databricks. What is real
> is the method: the same 12 rules, thresholds, score, drift alerts
> and incident workflow run on a real feed the same way, and every
> number below is recomputed from the data, never typed. Defects
> were planted on 7 days on purpose so the dips, alerts and
> incidents can be proven; every other day scores ~100, which is
> the control.

## Business question it answers

> "My reports run on a warehouse nobody checks. When the feed
> breaks, how do I find out the same morning — and prove what broke?"

Most small warehouses fail silently: a duplicate load doubles a
day's sales, orphan IDs drop revenue from every join, a late file
makes yesterday look empty — and the owner finds out weeks later
from a wrong number in a meeting. This pack answers it with a daily
DQ scorecard (12 weighted rules, one score per day), an SLA the
score is judged against, drift alerts when the score drops, and an
incident log — one incident per failed rule, with severity, owner
and a response deadline.

## The method (plainly stated)

**Medallion layers.** Bronze = orders exactly as received (6,365
rows, defects included). Silver = conformed, usable orders (6,130
rows); rejected rows go to quarantine with a written reason (235
rows), never silently dropped. Gold = daily sales by category (168
rows) plus a daily KPI row, aggregated from silver only — bad rows
never reach gold.

**Kept in silver on purpose:** a row missing its customer_id (the
sale is real; the customer link is what is missing — 38 such rows)
and a row with an invalid channel/payment code (normalised to
`Unknown` — 60 rows). Dropping real sales to make a score look
clean is how warehouses lie.

**12 weighted rules, scored daily** (weights sum to 100, so the
daily DQ score is 0–100): customer/product completeness (DQ01/02),
order-ID uniqueness (DQ03), amount validity (DQ04), revenue =
qty × price consistency (DQ05), customer/product referential
integrity (DQ06/07), channel/payment validity (DQ08),
business-date validity (DQ09), load freshness within 6 hours
(DQ10), volume drift vs the same-weekday median (DQ11), and gold
reconciliation to silver (DQ12). Rule status: pass / warn / fail
from per-rule thresholds (most warn below 99%, fail below 95%).

**Volume baseline is same-weekday on purpose.** A Saturday
legitimately runs ~20% above a weekday; comparing Saturday with a
weekday median would false-alarm every week and teach everyone to
ignore the monitor.

**SLA + alerts + incidents.** Daily score ≥ 95 = SLA met,
90–94.99 = at risk, < 90 = breached. A score drop of more than 3
points vs the trailing-7-day average raises a drift alert. Every
failed rule opens an incident at the next-day 07:00 monitor run:
severity critical (< 75% pass) / high (< 90%) / medium, response
SLA 4h / 8h / 24h.

**Limits, stated upfront:** SQLite locally, not Databricks (no
Delta Lake, no Unity Catalog, no streaming). The monitor scores the
feed it is given — orders that never arrive at all are only visible
through the volume-drift rule. Incident resolution times in the
sample are simulated to prove the workflow and MTTR maths.

## What is inside

| File | What it does |
|---|---|
| `outputs/dq_report_SAMPLE.pdf` | The deliverable: 2-page report — SLA record, the 7 defect days, rule performance, incident log |
| `outputs/dq_workbook_SAMPLE.xlsx` | The deliverable: Scorecard (live KPIs + 42-day table) + Rule Results (504 rows, formulas) + Rule Catalogue + Incidents + Gold Daily + Method |
| `outputs/dq_scorecard_SAMPLE.csv` | One row per day: rows per layer, DQ score, rule counts, SLA status |
| `outputs/dq_incidents_SAMPLE.csv` | The incident log: 13 incidents, severity, status, SLA due, owner |
| `outputs/dq_summary.json` | Machine-readable headline numbers — every other file reads it |
| `outputs/dq_score_trend.png` | Daily DQ score with SLA bands, worst day annotated |
| `outputs/rule_pass_rates.png` | Average pass rate per rule over 42 days |
| `outputs/daily_volume.png` | Bronze received vs silver kept per day (grey cap = quarantined) |
| `data/raw/bronze_orders_SAMPLE.csv` | Bronze feed as received: 6,365 rows, defects included |
| `data/raw/dim_customer_SAMPLE.csv` / `dim_product_SAMPLE.csv` | Dimensions: 200 customers, 40 products |
| `data/raw/data_manifest.json` | Generation contract + planted-defect list |
| `data/processed/dq_warehouse.db` | The built warehouse (SQLite — generated locally; NOT stored in the repo, rebuilds from the scripts) |
| `data/schema.sql` | Bronze + silver + quarantine + gold + DQ catalogue/results/scorecard/incidents DDL |
| `data/README.md` | Data dictionary + planted defects + known quirks |
| `sql/analysis_queries.sql` | The 12 analysis queries (layers, quarantine, scorecard, rules, incidents, reconciliation) |
| `docs/method.md` + `docs/method.pdf` | The run-book: layers, rules, SLA, incidents, how to run it on a real feed |
| `src/generate_data.py` | Makes the SAMPLE files (seed 42; NOT run on a real client feed) |
| `src/build_pipeline.py` | Bronze → silver/quarantine → gold + the 12-rule catalogue |
| `src/analysis.py` | The DQ monitor: 504 rule results, scorecard, incidents, drift alerts → summary JSON + CSVs |
| `src/build_charts.py` | Builds the 3 charts |
| `src/build_workbook.py` | Builds the workbook: 6 sheets, live formulas incl. _xlfn. MAXIFS/MINIFS/AGGREGATE |
| `src/recalc.py` | Recalculates the workbook in LibreOffice (headless) |
| `src/build_report.py` | Builds the 2-page report PDF |
| `src/build_method.py` | Renders docs/method.md as a PDF |
| `src/checks.py` | Verification suite — 298 checks, all passing (incl. LibreOffice recalc) |
| `src/run_all.py` | One-command rebuild + checks (`--client` skips SAMPLE generation) |
| `requirements.txt` | Pinned: `openpyxl==3.1.2`, `reportlab==5.0.1`, `matplotlib==3.8.4`, `numpy==1.26.4` (Python 3.12) |

## How it fits together

```
Bronze feed (6,365 rows) ──▶ bronze_orders ──▶ silver_orders (6,130)
   (defects included)           quarantine_orders (235, with reasons)
                                                        ▼
                              gold_daily_sales (168) + gold_daily_kpi (42)
                              dim_dq_rule (12 weighted rules)
                                                        ▼
                              src/analysis.py ──▶ fact_dq_result (504)
                                                  mart_dq_scorecard (42)
                                                  fact_incident (13)
                                                        ▼
                     src/build_workbook.py ──▶ dq_workbook_SAMPLE.xlsx
                     src/build_report.py   ──▶ dq_report_SAMPLE.pdf
                     src/build_charts.py   ──▶ 3 charts
                        ▲ src/checks.py verifies all of it (298 checks)
```

## Headline numbers (SAMPLE — Swat Valley Traders, 42 days)

- **Average DQ score 98.95; worst day 2026-10-06 at 91.73** (partial
  load + 20 missing customer IDs + 30 duplicate rows). 28 days
  scored a perfect 100.00.
- **SLA: met on 38 days, at risk on 4, breached on 0.** The 4
  at-risk days are exactly the heavy defect days (2026-09-15,
  2026-09-22, 2026-10-03, 2026-10-06).
- **504 rule results: 13 failures, 2 warnings.** Every failure opened
  an incident — **13 incidents, 11 resolved, 2 still investigating**
  (both from 2026-10-09, the newest defect day). Severity: 7
  critical, 5 high, 1 medium; mean time to resolve 5.64 hours, all
  resolved inside their SLA.
- **5 drift alerts** fired (score drop > 3 vs trailing-7-day
  average): 2026-09-15, 2026-09-22, 2026-09-29, 2026-10-03,
  2026-10-06.
- **Warehouse: 6,365 bronze → 6,130 silver + 235 quarantined.**
  Gold revenue **PKR 14,115,841** (6,130 orders, 14,284 units,
  gross profit PKR 3,404,683, 24.1% margin). Household is the
  largest category: PKR 6,167,691 of gold revenue.
- **Gold reconciliation (DQ12) passed at 100.00% every day** — gold
  revenue equals silver revenue to the paisa, all 42 days. The
  weakest rule on average was volume drift (DQ11, 96.17%), because
  the duplicate-load day and the partial-load day both moved volume.

## The 7 defect days (this is the point of the pack)

| Date | What was planted | Bronze → silver | DQ score | Rules failed |
|---|---|---|---|---|
| 2026-09-08 | 18 missing customer_id, 10 missing product_id | 143 → 133 | 97.93 | DQ01, DQ02 |
| 2026-09-15 | 60 duplicate order rows | 205 → 145 | 92.24 | DQ03, DQ11 |
| 2026-09-22 | 45 impossible revenues (≤ 0) | 140 → 95 | 93.57 | DQ04, DQ05 |
| 2026-09-29 | 35 orphan customer + 35 orphan product IDs | 147 → 77 | 95.71 | DQ06, DQ07 |
| 2026-10-03 | Whole day loaded 30 hours late | 174 → 174 | 92.00 | DQ10 |
| 2026-10-06 | Partial load + 20 missing IDs + 30 duplicates | 101 → 71 | **91.73** | DQ01, DQ03 (DQ11 warn) |
| 2026-10-09 | 30 invalid channels + 30 invalid payments + 20 wrong-partition rows | 146 → 126 | 95.62 | DQ08, DQ09 (DQ10 warn) |

Every planted defect was caught by its rule the next morning, and
no clean day failed a rule. That separation — dips only where the
defects are — is what makes the score trustworthy enough to act on.

## Same logic, three ways — and they must agree

The headline numbers exist in three forms: the SQL in `sql/`, the
workbook's formulas, and the report PDF. `src/checks.py` recomputes
all 504 rule pass rates and all 42 daily scores from the raw CSVs
with its own independent logic and compares them against the
database, the summary JSON, both CSVs, the workbook and the PDF —
a mistake in any one shows up as a failure. The workbook's formulas
were also recalculated in LibreOffice: every KPI and every daily
score matches the recompute, with zero error values, including the
`_xlfn.`-prefixed MAXIFS/MINIFS/AGGREGATE lookups.

## Reproduce it (2 minutes)

First time only: `pip install -r requirements.txt`, then one command
rebuilds everything and runs all 298 checks:

```bash
python3 src/run_all.py          # SAMPLE rebuild + checks
python3 src/run_all.py --client # your feed in data/raw/, same pipeline
```

The individual steps it runs, for reference:

```bash
python3 src/generate_data.py   # SAMPLE data -> data/raw/
python3 src/build_pipeline.py  # bronze/silver/gold -> data/processed/dq_warehouse.db
python3 src/analysis.py        # DQ monitor -> scorecard, incidents, summary
python3 src/build_charts.py    # 3 charts
python3 src/build_workbook.py  # outputs/dq_workbook_SAMPLE.xlsx
python3 src/recalc.py          # LibreOffice recalc -> outputs/.recalc/
python3 src/build_report.py    # outputs/dq_report_SAMPLE.pdf (2 pages)
python3 src/build_method.py    # docs/method.pdf
python3 src/checks.py          # 298 checks — expect all passing
```

On a real client feed, replace the three CSVs in `data/raw/` with
the real bronze feed and dimensions (same columns), keep the 12
rules and thresholds unchanged for the first month, and re-run
`python3 src/run_all.py --client` daily. A day with no feed at all still
gets a scorecard row (score 0, SLA breached) — it never vanishes. The `.db` file is never committed; it rebuilds from the
scripts.
