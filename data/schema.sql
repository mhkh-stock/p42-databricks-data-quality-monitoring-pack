-- P42 schema: Databricks-style medallion warehouse in SQLite.
-- Bronze = raw orders exactly as received (defects included).
-- Silver = conformed, usable orders; rejected rows in quarantine.
-- Gold   = daily sales aggregates the business reads.
-- DQ     = rule catalogue + daily rule results + scorecard + incidents.
-- Honest note: this is a Databricks-STYLE design (bronze/silver/gold,
-- expectations-style rules, SLA scorecard) built on SQLite locally.
-- There is no real Databricks workspace behind this sample.

CREATE TABLE bronze_orders (
    business_date TEXT, order_id TEXT, order_ts TEXT, customer_id TEXT,
    product_id TEXT, category TEXT, channel TEXT, payment_method TEXT,
    qty INTEGER, unit_price_pkr REAL, revenue_pkr REAL, cost_pkr REAL,
    loaded_at TEXT, source_system TEXT
);

CREATE TABLE dim_customer (
    customer_id TEXT PRIMARY KEY, segment TEXT, city TEXT
);

CREATE TABLE dim_product (
    product_id TEXT PRIMARY KEY, product_name TEXT, category TEXT,
    base_price_pkr REAL
);

-- Silver: one row per usable order. Missing-customer rows are kept
-- (the sale is real; the customer link is what is missing) and
-- invalid channel/payment values are normalised to 'Unknown'.
CREATE TABLE silver_orders (
    business_date TEXT, order_id TEXT PRIMARY KEY, order_ts TEXT,
    customer_id TEXT, product_id TEXT, category TEXT, channel TEXT,
    payment_method TEXT, qty INTEGER, unit_price_pkr REAL,
    revenue_pkr REAL, cost_pkr REAL, loaded_at TEXT
);

CREATE TABLE quarantine_orders (
    business_date TEXT, order_id TEXT, reason TEXT
);

-- Gold: daily sales by category + one KPI row per day.
CREATE TABLE gold_daily_sales (
    business_date TEXT, category TEXT, orders INTEGER, units INTEGER,
    revenue_pkr REAL, cost_pkr REAL, gross_profit_pkr REAL,
    PRIMARY KEY (business_date, category)
);

CREATE TABLE gold_daily_kpi (
    business_date TEXT PRIMARY KEY, orders INTEGER, units INTEGER,
    revenue_pkr REAL, cost_pkr REAL, gross_profit_pkr REAL,
    margin_pct REAL
);

-- DQ rule catalogue: 12 weighted rules, weights sum to 100.
-- status: pass_rate >= warn_below -> pass; >= fail_below -> warn;
-- otherwise fail.
CREATE TABLE dim_dq_rule (
    rule_id TEXT PRIMARY KEY, rule_name TEXT, dimension TEXT,
    layer TEXT, weight REAL, warn_below REAL, fail_below REAL,
    definition TEXT, sla TEXT
);

-- One row per day per rule: 42 days x 12 rules = 504 results.
CREATE TABLE fact_dq_result (
    business_date TEXT, rule_id TEXT, numerator REAL, denominator REAL,
    pass_rate_pct REAL, status TEXT, weight REAL,
    weighted_points REAL, detail TEXT,
    PRIMARY KEY (business_date, rule_id)
);

-- One row per day: the DQ scorecard.
CREATE TABLE mart_dq_scorecard (
    business_date TEXT PRIMARY KEY, bronze_rows INTEGER,
    silver_rows INTEGER, quarantined_rows INTEGER,
    dq_score REAL, rules_pass INTEGER, rules_warn INTEGER,
    rules_fail INTEGER, sla_status TEXT, gold_revenue_pkr REAL
);

-- One incident per failed rule (plus score-breach incidents).
CREATE TABLE fact_incident (
    incident_id TEXT PRIMARY KEY, business_date TEXT, rule_id TEXT,
    severity TEXT, status TEXT, detected_at TEXT, sla_due_at TEXT,
    resolved_at TEXT, owner TEXT, detail TEXT
);

CREATE TABLE mart_dq_summary (
    metric TEXT PRIMARY KEY, value REAL, note TEXT
);
