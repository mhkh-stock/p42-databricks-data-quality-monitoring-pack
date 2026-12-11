# Data — P42 Databricks-Style Data Quality Monitoring Pack

## Files

| File | Rows | What it is |
|---|---|---|
| `raw/bronze_orders_SAMPLE.csv` | 6,365 | Bronze orders exactly as received, planted defects included |
| `raw/dim_customer_SAMPLE.csv` | 200 | Customer dimension |
| `raw/dim_product_SAMPLE.csv` | 40 | Product dimension (4 categories x 10) |
| `raw/data_manifest.json` | — | Generation contract: seed, period, planted-defect list |
| `processed/dq_warehouse.db` | — | Built SQLite warehouse (NOT committed; rebuilds from the scripts) |
| `schema.sql` | — | Bronze + silver + quarantine + gold + DQ catalogue/results/scorecard/incidents DDL |

## `bronze_orders_SAMPLE.csv` — data dictionary

| Column | Type | Meaning |
|---|---|---|
| `business_date` | date | Day partition the row landed in (2026-08-31 to 2026-10-11, 42 days) |
| `order_id` | text | Order line id, e.g. `SVT-20260901-0001` (duplicates planted on 2 days) |
| `order_ts` | timestamp | When the order was placed |
| `customer_id` | text | Customer key; blank on planted missing-ID rows |
| `product_id` | text | Product key; blank on planted missing-ID rows |
| `category` | text | Grocery, Beverages, Personal Care, Household |
| `channel` | text | Walk-in, Phone, Online (`UNKNOWN_SRC` planted) |
| `payment_method` | text | Cash, Card, Mobile Wallet (`Barter` planted) |
| `qty` | integer | Units on the order line |
| `unit_price_pkr` | real | Price per unit (PKR) |
| `revenue_pkr` | real | Line revenue; should equal qty x unit_price |
| `cost_pkr` | real | Line cost; should be below revenue |
| `loaded_at` | timestamp | When the row reached bronze (freshness is loaded_at − order_ts) |
| `source_system` | text | Feed label (`POS+Online (SAMPLE)`) |

Derived (computed by the pipeline, never typed): silver conformance
and quarantine reason, gold daily aggregates, the 12 daily rule pass
rates, the weighted DQ score, SLA status, incidents. See
`docs/method.md`.

## Planted defects (7 days) — the monitor must catch every one

| Date | Problem | Rules that must fail |
|---|---|---|
| 2026-09-08 | 18 missing customer_id, 10 missing product_id | DQ01, DQ02 |
| 2026-09-15 | 60 duplicate order rows appended | DQ03, DQ11 (volume) |
| 2026-09-22 | 45 rows with revenue ≤ 0 | DQ04, DQ05 |
| 2026-09-29 | 35 orphan customer_ids + 35 orphan product_ids | DQ06, DQ07 |
| 2026-10-03 | Whole day loaded 30 hours late | DQ10 |
| 2026-10-06 | Partial load (45% volume) + 20 missing customer_id + 30 duplicates | DQ01, DQ03 (DQ11 warns) |
| 2026-10-09 | 30 invalid channels + 30 invalid payments + 20 wrong-partition rows | DQ08, DQ09 |

235 rows are quarantined in total. Rows missing only a customer_id
and rows with invalid channel/payment codes stay in silver (the sale
is real); everything else defective is quarantined with a reason.

## Known quirks of this SAMPLE

- This is a Databricks-STYLE design on SQLite. No real Databricks
  workspace, Delta Lake or Unity Catalog is involved.
- Incident detection/resolution times are simulated (next-day 07:00
  monitor run; resolution by severity) to prove the workflow and
  MTTR maths. The 2 incidents from 2026-10-09 are left
  investigating on purpose.
- Weekends run ~10–20% above weekdays and volume grows ~0.3%/day in
  the generation settings. Those are generation settings, not
  measured results; measured results are computed from the rows.
- Gold revenue counts silver rows only, so defect days show lower
  gold revenue — that is the point: bad rows never reach gold.
