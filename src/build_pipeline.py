#!/usr/bin/env python3
"""Build the medallion warehouse in SQLite (P42).

Bronze: raw orders exactly as received, defects included.
Silver: conformed usable orders. Quarantined (with reason):
  duplicate order_id (second copy), impossible amounts
  (qty/price/revenue <= 0 or cost >= revenue), orphan customer or
  product id, missing product_id, order_date != business_date.
  Kept in silver: missing customer_id (sale is real, link missing);
  invalid channel/payment normalised to 'Unknown'.
Gold: daily sales by category + daily KPI, aggregated from silver.
Also loads the 12-rule DQ catalogue (dim_dq_rule). The daily rule
evaluation itself lives in src/analysis.py.

Databricks-style design on SQLite locally -- no real Databricks
workspace is involved (stated plainly in the README).

Run: python3 src/build_pipeline.py
Output: data/processed/dq_warehouse.db
"""
import csv
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "processed" / "dq_warehouse.db"
SCHEMA = ROOT / "data" / "schema.sql"

ALLOWED_CHANNELS = {"Walk-in", "Phone", "Online"}
ALLOWED_PAYMENTS = {"Cash", "Card", "Mobile Wallet"}

# rule_id, name, dimension, layer, weight, warn_below, fail_below,
# definition, SLA. Weights sum to 100 (checked in checks.py).
RULES = [
    ("DQ01", "Customer ID completeness", "Completeness", "bronze", 12,
     99, 95, "% bronze rows with a non-empty customer_id",
     ">= 99% of rows carry a customer_id"),
    ("DQ02", "Product ID completeness", "Completeness", "bronze", 8,
     99, 95, "% bronze rows with a non-empty product_id",
     ">= 99% of rows carry a product_id"),
    ("DQ03", "Order ID uniqueness", "Uniqueness", "bronze", 12,
     99, 95, "distinct order_id / bronze rows",
     ">= 99% distinct order_ids (no duplicate loads)"),
    ("DQ04", "Amount validity", "Validity", "bronze", 12,
     99, 95, "% rows with qty > 0, unit_price > 0, revenue > 0 "
     "and 0 <= cost < revenue",
     ">= 99% of rows have possible amounts"),
    ("DQ05", "Revenue calculation consistency", "Consistency", "bronze", 8,
     99, 95, "% rows where |revenue - qty x unit_price| <= PKR 1",
     ">= 99% of rows reconcile to qty x price"),
    ("DQ06", "Customer referential integrity", "Referential integrity",
     "silver", 10, 99, 95,
     "% non-empty customer_ids found in dim_customer",
     ">= 99% of customer_ids exist in the dimension"),
    ("DQ07", "Product referential integrity", "Referential integrity",
     "silver", 8, 99, 95,
     "% non-empty product_ids found in dim_product",
     ">= 99% of product_ids exist in the dimension"),
    ("DQ08", "Channel / payment validity", "Validity", "bronze", 6,
     99, 95, "% rows with an allowed channel AND payment method",
     ">= 99% of rows use allowed codes"),
    ("DQ09", "Business-date validity", "Validity", "bronze", 6,
     99, 95, "% rows where order_date = business_date (partition)",
     ">= 99% of rows land in the right day partition"),
    ("DQ10", "Load freshness", "Freshness", "bronze", 8,
     95, 85, "% rows loaded within 6 hours of the order",
     ">= 95% of rows loaded within 6 hours"),
    ("DQ11", "Volume drift", "Volume / drift", "bronze", 6,
     70, 40, "score from |today's rows - same-weekday median| / "
     "median: 100 at <=10% drift, -2 points per extra % (floor 0); "
     "status pass <=25% drift, warn <=40%, fail above",
     "daily volume within 25% of the same-weekday median"),
    ("DQ12", "Gold reconciliation", "Reconciliation", "gold", 4,
     99.9, 99, "100 - |gold revenue - silver revenue| / silver "
     "revenue x 100 for the day",
     "gold revenue reconciles to silver within 0.1%"),
]


COLS = {
    "dim_customer_SAMPLE.csv": ["customer_id", "segment", "city"],
    "dim_product_SAMPLE.csv": ["product_id", "product_name", "category",
                               "base_price_pkr"],
    "bronze_orders_SAMPLE.csv": ["business_date", "order_id", "order_ts",
        "customer_id", "product_id", "category", "channel",
        "payment_method", "qty", "unit_price_pkr", "revenue_pkr",
        "cost_pkr", "loaded_at", "source_system"],
}


def fail(msg):
    print(f"FAIL: {msg}", file=sys.stderr)
    raise SystemExit(1)


def read_csv(name):
    path = RAW / name
    if not path.is_file():
        fail(f"missing input {path} - restore it or run "
             "src/generate_data.py for the SAMPLE files; existing "
             "database left untouched")
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            fail(f"{name} is empty (no header); database left untouched")
        got = [c.strip() for c in reader.fieldnames]
        if got != COLS[name]:
            fail(f"{name} columns {got} do not match expected "
                 f"{COLS[name]}; database left untouched")
        rows = [{k.strip(): (v.strip() if isinstance(v, str) else v)
                 for k, v in r.items() if k is not None} for r in reader]
    if not rows:
        fail(f"{name} has a header but no data rows; database untouched")
    return rows


def parse_ts(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return None


def main():
    # Validate everything BEFORE touching the existing database.
    if not SCHEMA.is_file():
        fail(f"missing {SCHEMA}; database left untouched")
    customers = read_csv("dim_customer_SAMPLE.csv")
    products = read_csv("dim_product_SAMPLE.csv")
    bronze = read_csv("bronze_orders_SAMPLE.csv")
    for name, rows, key in (("dim_customer", customers, "customer_id"),
                            ("dim_product", products, "product_id")):
        ids = [r[key] for r in rows]
        if not all(ids) or len(set(ids)) != len(ids):
            fail(f"{name}: {key} values must be non-blank and unique; "
                 "database left untouched")
    for i, r in enumerate(products, start=2):
        try:
            float(r["base_price_pkr"])
        except ValueError:
            fail(f"dim_product_SAMPLE.csv line {i}: unparseable "
                 "base_price_pkr; database left untouched")
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA.read_text())
    cur = con.cursor()
    cur.executemany("INSERT INTO dim_customer VALUES (?,?,?)",
                    [(r["customer_id"], r["segment"], r["city"])
                     for r in customers])
    cur.executemany("INSERT INTO dim_product VALUES (?,?,?,?)",
                    [(r["product_id"], r["product_name"], r["category"],
                      float(r["base_price_pkr"])) for r in products])
    cust_ids = {r["customer_id"] for r in customers}
    prod_ids = {r["product_id"] for r in products}

    # Bronze keeps every row; unparseable amounts land as NULL there
    # and are quarantined below with a reason, never a crash.
    for r in bronze:
        try:
            r["_qty"] = int(r["qty"])
            r["_price"] = float(r["unit_price_pkr"])
            r["_rev"] = float(r["revenue_pkr"])
            r["_cost"] = float(r["cost_pkr"])
        except ValueError:
            r["_qty"] = r["_price"] = r["_rev"] = r["_cost"] = None
    cur.executemany(
        "INSERT INTO bronze_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["business_date"], r["order_id"], r["order_ts"],
          r["customer_id"] or None, r["product_id"] or None, r["category"],
          r["channel"], r["payment_method"], r["_qty"],
          r["_price"], r["_rev"], r["_cost"], r["loaded_at"],
          r["source_system"]) for r in bronze])

    # Silver: conform, quarantine with a reason, never silently drop.
    prod_category = {r["product_id"]: r["category"] for r in products}
    seen, silver, quarantine = set(), [], []
    for r in bronze:
        qty, price, rev, cost = r["_qty"], r["_price"], r["_rev"], r["_cost"]
        if not r["order_id"]:
            reason = "missing order_id"
        elif qty is None:
            reason = "unparseable amounts (qty/price/revenue/cost)"
        elif (parse_ts(r["order_ts"]) is None
              or parse_ts(r["loaded_at"]) is None
              or len(r["business_date"]) != 10):
            reason = "unparseable order/loaded timestamp or business_date"
        elif r["order_id"] in seen:
            reason = "duplicate order_id (second copy dropped)"
        elif qty <= 0 or price <= 0 or rev <= 0 or cost < 0 or cost >= rev:
            reason = "impossible amounts (qty/price/revenue/cost)"
        elif not r["product_id"]:
            reason = "missing product_id"
        elif r["customer_id"] and r["customer_id"] not in cust_ids:
            reason = "orphan customer_id (not in dim_customer)"
        elif r["product_id"] not in prod_ids:
            reason = "orphan product_id (not in dim_product)"
        elif r["order_ts"][:10] != r["business_date"]:
            reason = "order_date != business_date (wrong partition)"
        else:
            reason = None
        seen.add(r["order_id"])
        if reason:
            quarantine.append((r["business_date"], r["order_id"], reason))
            continue
        channel = next((c for c in ALLOWED_CHANNELS
                        if c.lower() == r["channel"].lower()), "Unknown")
        payment = next((c for c in ALLOWED_PAYMENTS
                        if c.lower() == r["payment_method"].lower()),
                       "Unknown")
        silver.append((
            r["business_date"], r["order_id"], r["order_ts"],
            r["customer_id"] or None, r["product_id"],
            prod_category.get(r["product_id"], r["category"]),
            channel, payment,
            qty, price, rev, cost, r["loaded_at"]))
    cur.executemany("INSERT INTO silver_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    silver)
    cur.executemany("INSERT INTO quarantine_orders VALUES (?,?,?)",
                    quarantine)

    # Gold aggregates from silver.
    cur.execute("""
        INSERT INTO gold_daily_sales
        SELECT business_date, category, COUNT(*), SUM(qty),
               ROUND(SUM(revenue_pkr),2), ROUND(SUM(cost_pkr),2),
               ROUND(SUM(revenue_pkr)-SUM(cost_pkr),2)
        FROM silver_orders GROUP BY business_date, category""")
    cur.execute("""
        INSERT INTO gold_daily_kpi
        SELECT business_date, COUNT(*), SUM(qty),
               ROUND(SUM(revenue_pkr),2), ROUND(SUM(cost_pkr),2),
               ROUND(SUM(revenue_pkr)-SUM(cost_pkr),2),
               ROUND(100.0*(SUM(revenue_pkr)-SUM(cost_pkr))
                     /SUM(revenue_pkr),2)
        FROM silver_orders GROUP BY business_date""")

    cur.executemany("INSERT INTO dim_dq_rule VALUES (?,?,?,?,?,?,?,?,?)",
                    RULES)
    con.commit()
    counts = {t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("bronze_orders", "silver_orders",
                        "quarantine_orders", "gold_daily_sales",
                        "gold_daily_kpi", "dim_dq_rule")}
    con.close()
    print(" ".join(f"{k}={v}" for k, v in counts.items()))
    print(f"wrote {DB}")


if __name__ == "__main__":
    main()
