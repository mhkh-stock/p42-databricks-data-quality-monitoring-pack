# P42 — Package Note (Fiverr-ready)

**Gig title:** I will build a data quality monitoring pack for your warehouse — daily DQ scorecard, 12 rules, SLA alerts and an incident log (Databricks-style bronze/silver/gold)

**What the client gets:** an ongoing data-quality monitor for one
small warehouse or daily feed, not a one-off cleaning job: a
bronze/silver/gold warehouse (SQLite locally, Databricks-style
design that ports table-for-table to a real Databricks workspace);
12 weighted DQ rules scored every day — completeness, uniqueness,
validity, revenue consistency, referential integrity, freshness,
volume drift and gold reconciliation; a daily DQ scorecard (one
score per day, 0–100) judged against an SLA (≥ 95 met, 90–94.99 at
risk, < 90 breached); drift alerts when the score drops more than 3
points versus its trailing-7-day average; an incident log — one
incident per failed rule, with severity (critical/high/medium),
owner and a response deadline (4h/8h/24h); quarantine with a
written reason for every rejected row, so nothing is silently
dropped; a 2-page report PDF plus a live-formula Excel workbook
(Scorecard, 504 rule results, rule catalogue, incidents, gold
daily); a run-book (method.md + PDF) so the client's own team can
run the monitor themselves; and data-quality checks as code that
re-prove the whole pack from the raw files. Delivered as a GitHub
repo they can re-run on their own daily feed.

**Honest note (in the repo, stated plainly):** this is a sample
delivery on synthetic data — a fictional shop in Mingora, 42 days
(31 Aug – 11 Oct 2026), 6,365 bronze rows, and it is a
Databricks-STYLE design on SQLite, not a real Databricks deployment
(no Delta Lake, no Unity Catalog). The skill and the method are
real, the business is not. Defects were planted on 7 days so the
monitor could be proven: average DQ score 98.97, worst day
2026-10-06 at 91.73 (partial load + missing IDs + duplicates), SLA
met 38 days / at risk 4 / breached 0, 13 rule failures → 13
incidents (11 resolved inside SLA, 2 investigating), 5 drift
alerts, 235 rows quarantined with reasons, gold revenue
PKR 14,115,841 reconciled to silver at 100.00% every day. No clean
day failed a rule — the dips line up with the defects, not noise.

## Tiers (Hashir's band)

| Tier | Price | Delivery | Includes |
|---|---|---|---|
| Basic | $20 | 2 days | The DQ scorecard for one feed: bronze/silver/gold build from the client's daily file, the 12-rule catalogue scored over their history, and the 2-page report PDF + live-formula workbook (Scorecard + Rule Results) — so the client sees their own data-quality score before any daily automation is wired up |
| Standard | $65 | 4 days | Everything in Basic + the full monitoring system: SLA thresholds, score-drop drift alerts, the incident log with severity/owner/response deadlines, quarantine-with-reason, the Rule Catalogue + Incidents + Gold Daily sheets, and the data-quality checks as code |
| Premium | $140 | 6 days | Everything in Standard + a worked run on the client's own feed and dimensions with the scorecard, workbook, incidents and report rebuilt from their data, threshold tuning guidance for their first month, the run-book (method.md + PDF) so their team can run it themselves, and 1 revision round |

**What's NOT included:** a real Databricks workspace (this pack is
the Databricks-style design on SQLite; provisioning Databricks,
Delta Lake or Unity Catalog is the client's cloud account and a
separate engagement); the client's data itself (this service
monitors the daily feed they share — order id, timestamps,
customer/product keys, amounts, load time — 4+ weeks of history is
enough to start); fixing the source systems that produce bad rows
(the monitor proves what broke and where; the fix is theirs or a
separate cleansing service — P2/P35/P39); a dashboard/BI build on
top of gold (separate service — P38).

**Delivery time note:** counts from the day the client shares their
daily feed file and dimensions — not from order placement. A feed
with fewer than 4 weeks of history can be scored, but the volume
baseline and drift alerts are thinner and the pack says so plainly.

**Proof this service works:** this repo's SAMPLE — 42 days, 504 rule
results, every planted defect caught by its rule the next morning
and no clean day failing; a verified 2-page report PDF; a workbook
whose formulas were recalculated in LibreOffice with zero error
values (including the _xlfn. MAXIFS/MINIFS/AGGREGATE lookups); and a
full verification suite passing.
