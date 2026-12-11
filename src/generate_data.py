#!/usr/bin/env python3
"""Generate the SAMPLE warehouse feed for P42 (Swat Valley Traders).

42 days, Mon 2026-08-31 -> Sun 2026-10-11. One bronze row per order
line as received from the (fictional) POS/e-commerce source, plus
customer and product dimensions. Planted defects on specific days so
the DQ monitor has real failures to catch (see DEFECTS below and
data_manifest.json). Every other day is clean, so a clean day must
score ~100 and a defect day must dip -- that is the proof.

Deterministic: seed 42. Run: python3 src/generate_data.py
Outputs: data/raw/bronze_orders_SAMPLE.csv,
         data/raw/dim_customer_SAMPLE.csv,
         data/raw/dim_product_SAMPLE.csv,
         data/raw/data_manifest.json
"""
import csv
import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

SEED = 42
START = date(2026, 8, 31)   # a Monday
DAYS = 42
BASE_ORDERS = 135
WEEKEND = {5: 1.20, 6: 1.10}        # weekday(): Sat=5, Sun=6
DAILY_GROWTH = 0.003

CATEGORIES = {
    "Grocery":       {"price": (180, 1400), "cost_rate": 0.82},
    "Beverages":     {"price": (90, 650),   "cost_rate": 0.78},
    "Personal Care": {"price": (250, 1800), "cost_rate": 0.72},
    "Household":     {"price": (350, 3200), "cost_rate": 0.75},
}
CHANNELS = [("Walk-in", 0.55), ("Phone", 0.20), ("Online", 0.25)]
PAYMENTS = [("Cash", 0.60), ("Card", 0.25), ("Mobile Wallet", 0.15)]
CITIES = ["Mingora", "Saidu Sharif", "Barikot", "Matta", "Khwaza Khela"]

# Planted defects: business_date -> what was done to that day's feed.
# Counts are exact and recorded in the manifest; checks.py re-counts
# them from the raw CSV independently.
DEFECTS = {
    "2026-09-08": "18 rows missing customer_id, 10 rows missing product_id",
    "2026-09-15": "60 duplicate order rows appended (same order_id)",
    "2026-09-22": "45 rows with impossible revenue (<= 0)",
    "2026-09-29": "35 orphan customer_ids + 35 orphan product_ids",
    "2026-10-03": "whole day loaded 30 hours late (freshness breach)",
    "2026-10-06": "partial load (45% volume) + 20 missing customer_id "
                  "+ 30 duplicate rows -- the worst day",
    "2026-10-09": "30 invalid channel codes + 30 invalid payment codes "
                  "+ 20 rows with order_date != business_date",
}


def pick(rng, weighted):
    x, acc = rng.random(), 0.0
    for name, w in weighted:
        acc += w
        if x <= acc:
            return name
    return weighted[-1][0]


def build_dims(rng):
    customers = [{"customer_id": f"C{i:03d}",
                  "segment": "Wholesale" if i % 5 == 0 else "Retail",
                  "city": CITIES[i % len(CITIES)]}
                 for i in range(1, 201)]
    products, n = [], 0
    for cat, p in CATEGORIES.items():
        for j in range(1, 11):
            n += 1
            lo, hi = p["price"]
            products.append({
                "product_id": f"P{n:02d}",
                "product_name": f"{cat} item {j:02d}",
                "category": cat,
                "base_price_pkr": round(lo + (hi - lo) * (j - 1) / 9, 2)})
    return customers, products


def gen_day(rng, day, day_idx, customers, products):
    factor = WEEKEND.get(day.weekday(), 1.0) * (1 + DAILY_GROWTH * day_idx)
    if day.isoformat() == "2026-10-06":
        factor *= 0.45                      # partial load
    n = max(10, int(round(BASE_ORDERS * factor * rng.gauss(1.0, 0.05))))
    rows = []
    for k in range(1, n + 1):
        prod = rng.choice(products)
        qty = rng.choices([1, 2, 3, 4, 5, 6],
                          weights=[35, 28, 18, 10, 6, 3])[0]
        unit_price = round(prod["base_price_pkr"] * rng.uniform(0.97, 1.03), 2)
        revenue = round(qty * unit_price, 2)
        cost = round(revenue * CATEGORIES[prod["category"]]["cost_rate"]
                     * rng.gauss(1.0, 0.02), 2)
        if cost >= revenue:                 # keep clean rows valid
            cost = round(revenue * 0.95, 2)
        order_ts = datetime(day.year, day.month, day.day,
                            rng.randint(8, 21), rng.randint(0, 59))
        loaded = order_ts + timedelta(hours=rng.uniform(1, 4))
        rows.append({
            "business_date": day.isoformat(),
            "order_id": f"SVT-{day:%Y%m%d}-{k:04d}",
            "order_ts": order_ts.strftime("%Y-%m-%d %H:%M"),
            "customer_id": rng.choice(customers)["customer_id"],
            "product_id": prod["product_id"],
            "category": prod["category"],
            "channel": pick(rng, CHANNELS),
            "payment_method": pick(rng, PAYMENTS),
            "qty": qty, "unit_price_pkr": unit_price,
            "revenue_pkr": revenue, "cost_pkr": cost,
            "loaded_at": loaded.strftime("%Y-%m-%d %H:%M"),
            "source_system": "POS+Online (SAMPLE)"})
    return rows


def plant_defects(rng, rows_by_day):
    """Mutate/extend specific days. Exact counts, first-N rows after a
    seeded shuffle so the defect rows are spread through the day."""
    def take(day, count, offset=0):
        rows = rows_by_day[day][:]
        rng.shuffle(rows)
        return rows[offset:offset + count]

    # Disjoint slices of one shuffle per day, so defect counts add up
    # exactly (no row carries two planted defects).
    def slices(day, sizes):
        rows = rows_by_day[day][:]
        rng.shuffle(rows)
        out, i = [], 0
        for s in sizes:
            out.append(rows[i:i + s]); i += s
        return out

    a, b = slices("2026-09-08", [18, 10])
    for r in a: r["customer_id"] = ""
    for r in b: r["product_id"] = ""
    rows_by_day["2026-09-15"] += [dict(r) for r in take("2026-09-15", 60)]
    for i, r in enumerate(take("2026-09-22", 45)):
        r["revenue_pkr"] = -abs(r["revenue_pkr"]) if i % 2 == 0 else 0.0
    a, b = slices("2026-09-29", [35, 35])
    for i, r in enumerate(a): r["customer_id"] = f"C9{i:02d}"
    for i, r in enumerate(b): r["product_id"] = f"P9{i:02d}"
    for r in rows_by_day["2026-10-03"]:
        loaded = datetime.strptime(r["loaded_at"], "%Y-%m-%d %H:%M")
        r["loaded_at"] = (loaded + timedelta(hours=30)).strftime(
            "%Y-%m-%d %H:%M")
    a, b = slices("2026-10-06", [20, 30])
    for r in a: r["customer_id"] = ""
    rows_by_day["2026-10-06"] += [dict(r) for r in b]
    a, b, c = slices("2026-10-09", [30, 30, 20])
    for r in a: r["channel"] = "UNKNOWN_SRC"
    for r in b: r["payment_method"] = "Barter"
    for r in c:
        ts = datetime.strptime(r["order_ts"], "%Y-%m-%d %H:%M")
        r["order_ts"] = (ts + timedelta(days=3)).strftime("%Y-%m-%d %H:%M")

def main():
    rng = random.Random(SEED)
    RAW.mkdir(parents=True, exist_ok=True)
    customers, products = build_dims(rng)
    rows_by_day = {}
    for i in range(DAYS):
        day = START + timedelta(days=i)
        rows_by_day[day.isoformat()] = gen_day(rng, day, i, customers,
                                               products)
    clean_counts = {d: len(r) for d, r in rows_by_day.items()}
    plant_defects(rng, rows_by_day)
    rows = [r for d in sorted(rows_by_day) for r in rows_by_day[d]]

    fields = ["business_date", "order_id", "order_ts", "customer_id",
              "product_id", "category", "channel", "payment_method",
              "qty", "unit_price_pkr", "revenue_pkr", "cost_pkr",
              "loaded_at", "source_system"]
    with open(RAW / "bronze_orders_SAMPLE.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with open(RAW / "dim_customer_SAMPLE.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["customer_id", "segment", "city"])
        w.writeheader()
        w.writerows(customers)
    with open(RAW / "dim_product_SAMPLE.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["product_id", "product_name",
                                          "category", "base_price_pkr"])
        w.writeheader()
        w.writerows(products)

    manifest = {
        "project": "P42 Databricks-Style Data Quality Monitoring Pack",
        "company_sample": "Swat Valley Traders, Mingora (fictional)",
        "seed": SEED,
        "period": {"start": START.isoformat(),
                   "end": (START + timedelta(days=DAYS - 1)).isoformat(),
                   "days": DAYS},
        "counts": {"bronze_rows": len(rows),
                   "customers": len(customers),
                   "products": len(products),
                   "clean_rows_before_defects": sum(clean_counts.values())},
        "planted_defects": [{"date": d, "problem": p}
                            for d, p in sorted(DEFECTS.items())],
        "note": "SAMPLE data generated with a fixed seed. Defects were "
                "planted on purpose so the DQ rules, score dips, drift "
                "alerts and incidents can be proven. Generation "
                "settings are not measured results; measured results "
                "are computed by src/analysis.py.",
    }
    with open(RAW / "data_manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"wrote {len(rows)} bronze rows over {DAYS} days, "
          f"{len(customers)} customers, {len(products)} products")
    print(f"planted defects on {len(DEFECTS)} days: "
          + ", ".join(sorted(DEFECTS)))


if __name__ == "__main__":
    main()
