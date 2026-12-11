# P42 — Method: Databricks-Style Data Quality Monitoring Pack

## What this pack is

An ongoing data-quality monitor for a small warehouse: every day the
incoming orders feed is scored by 12 weighted rules, the score is
tracked against an SLA, and every failed rule opens an incident with
a severity, an owner and a response deadline. The design follows the
Databricks medallion pattern (bronze, silver, gold) with
expectations-style rules. Honest note: it is built on SQLite
locally. There is no real Databricks workspace behind this sample;
the tables, rules and scoring port to Databricks table-for-table,
but nothing here ran on Databricks.

The client in the sample is the fictional Swat Valley Traders,
Mingora. The window is 42 days, Mon 2026-08-31 to Sun 2026-10-11.

## The medallion layers

- Bronze: orders exactly as received, defects included (6,365 rows).
- Silver: conformed, usable orders (6,130 rows). A row is quarantined
  with a written reason when it is a duplicate order_id, has
  impossible amounts, is missing its product_id, points at a
  customer or product that does not exist, or landed in the wrong
  day partition (235 rows quarantined in the sample).
- Kept in silver on purpose: a row missing its customer_id (the sale
  is real, the customer link is what is missing) and a row with an
  invalid channel or payment code (normalised to Unknown). Dropping
  real sales to make a score look clean is how warehouses lie.
- Gold: daily sales by category (168 rows) plus a daily KPI row,
  aggregated from silver only.

## The 12 rules and the score

Each rule is evaluated once per day and stored with its numerator,
denominator and pass rate. Weights sum to 100, so the daily DQ score
is the weighted sum of pass rates, on a 0 to 100 scale.

- DQ01 Customer ID completeness, weight 12, bronze
- DQ02 Product ID completeness, weight 8, bronze
- DQ03 Order ID uniqueness, weight 12, bronze
- DQ04 Amount validity, weight 12, bronze
- DQ05 Revenue calculation consistency, weight 8, bronze
- DQ06 Customer referential integrity, weight 10, silver dimensions
- DQ07 Product referential integrity, weight 8, silver dimensions
- DQ08 Channel and payment validity, weight 6, bronze
- DQ09 Business-date validity, weight 6, bronze
- DQ10 Load freshness within 6 hours, weight 8, bronze
- DQ11 Volume drift versus same-weekday median, weight 6, bronze
- DQ12 Gold reconciliation to silver revenue, weight 4, gold

Rule status comes from per-rule thresholds: at or above the warn
threshold is a pass, at or above the fail threshold is a warning,
below that is a fail. Most rules warn below 99 percent and fail
below 95 percent. Freshness warns below 95 and fails below 85.
Volume drift is scored, not a plain pass rate: 100 points at 10
percent drift or less, minus 2 points per extra percent of drift,
floor 0; it warns above 25 percent drift and fails above 40 percent.

The volume baseline is the median of previous same-weekday volumes.
A Saturday legitimately runs about 20 percent above a weekday, so
comparing Saturday with a weekday median would false-alarm every
week and teach everyone to ignore the monitor.

## SLA, drift alerts and incidents

- Daily SLA: score at least 95 is met, 90 to 94.99 is at risk,
  below 90 is breached. Sample result: 38 met, 4 at risk, 0 breached.
- Drift alert: a score drop of more than 3 points versus the
  trailing-7-day average score. Five fired in the sample.
- Incident: one per failed rule, detected at the next-day 07:00
  monitor run. Severity is critical below 75 percent pass, high
  below 90 percent, medium otherwise. Response SLA is 4, 8 or 24
  hours by severity. Sample result: 13 incidents, 11 resolved,
  2 still investigating, mean time to resolve 5.6 hours.

## The planted defects (so the monitor can be proven)

Defects were planted on 7 of the 42 days: missing IDs on 2026-09-08,
60 duplicate rows on 2026-09-15, 45 impossible revenues on
2026-09-22, 70 orphan dimension IDs on 2026-09-29, a 30-hour-late
load on 2026-10-03, a partial load with missing IDs and duplicates
on 2026-10-06 (the worst day, score 91.73), and invalid codes plus
wrong-partition rows on 2026-10-09. Every other day scores about
100, which is the control: the dips line up with the defects, not
with noise.

## How to run it on a real feed

- Replace the three CSVs in data/raw with the real bronze feed and
  dimensions, keeping the same columns, and skip generate_data.py.
- Keep the 12 rules and thresholds unchanged for the first month.
- Run build_pipeline.py then analysis.py daily (or schedule them);
  read the scorecard CSV, workbook or report PDF each morning.
- Work incidents oldest-first by severity. Quarantined rows are
  never deleted: fix the source, replay the day partition, and the
  score recovers on its own.
- Only tune weights or thresholds after a month of incidents. A
  threshold tuned before the first incident is a guess.

## Limits, stated plainly

- SQLite locally, not Databricks: no Delta Lake, no Unity Catalog,
  no streaming. The design is Databricks-style; the runtime is not.
- The monitor scores the feed it is given. It cannot see orders that
  never arrived at all, except through the volume-drift rule.
- Freshness uses the loaded_at timestamp in the feed; if the source
  lies about load time, the rule believes it.
- Incident resolution times in the sample are simulated to show the
  workflow and MTTR calculation. On a real feed they come from the
  team's actual incident handling.
