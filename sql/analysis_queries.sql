-- P42 analysis queries (run against data/processed/dq_warehouse.db).
-- Every query here has a Python twin in src/analysis.py /
-- src/checks.py; the two must agree, or the pack does not ship.

-- Q1: layer row counts (expect bronze 6365, silver 6130,
-- quarantine 235, gold daily sales 168).
SELECT 'bronze' AS layer, COUNT(*) AS rows FROM bronze_orders
UNION ALL SELECT 'silver', COUNT(*) FROM silver_orders
UNION ALL SELECT 'quarantine', COUNT(*) FROM quarantine_orders
UNION ALL SELECT 'gold_daily_sales', COUNT(*) FROM gold_daily_sales;

-- Q2: quarantine reasons (why rows were rejected).
SELECT reason, COUNT(*) AS rows FROM quarantine_orders
GROUP BY reason ORDER BY rows DESC;

-- Q3: daily scorecard, worst days first.
SELECT business_date, dq_score, rules_fail, sla_status,
       bronze_rows, silver_rows, quarantined_rows
FROM mart_dq_scorecard ORDER BY dq_score ASC LIMIT 10;

-- Q4: SLA record over the 42 days (expect 38 met, 4 at risk,
-- 0 breached).
SELECT sla_status, COUNT(*) AS days, ROUND(AVG(dq_score), 2) AS avg_score
FROM mart_dq_scorecard GROUP BY sla_status;

-- Q5: rule performance: average / worst pass rate, fails, warns.
SELECT r.rule_id, r.rule_name, r.weight,
       ROUND(AVG(f.pass_rate_pct), 2) AS avg_pass_rate,
       ROUND(MIN(f.pass_rate_pct), 2) AS worst_pass_rate,
       SUM(f.status = 'fail') AS fails,
       SUM(f.status = 'warn') AS warns
FROM dim_dq_rule r JOIN fact_dq_result f ON f.rule_id = r.rule_id
GROUP BY r.rule_id ORDER BY avg_pass_rate ASC;

-- Q6: every failed rule result (expect 13).
SELECT business_date, rule_id, ROUND(pass_rate_pct, 2) AS pass_rate,
       detail
FROM fact_dq_result WHERE status = 'fail'
ORDER BY business_date, rule_id;

-- Q7: incidents by severity and status.
SELECT severity, status, COUNT(*) AS incidents
FROM fact_incident GROUP BY severity, status
ORDER BY severity, status;

-- Q8: open incidents (expect 2, both from 2026-10-09).
SELECT incident_id, business_date, rule_id, severity, owner, detail
FROM fact_incident WHERE status != 'resolved' ORDER BY incident_id;

-- Q9: gold totals for the 42 days.
SELECT SUM(orders) AS orders, SUM(units) AS units,
       ROUND(SUM(revenue_pkr), 2) AS revenue,
       ROUND(SUM(gross_profit_pkr), 2) AS gross_profit
FROM gold_daily_kpi;

-- Q10: gold revenue by category.
SELECT category, SUM(orders) AS orders,
       ROUND(SUM(revenue_pkr), 2) AS revenue,
       ROUND(SUM(gross_profit_pkr), 2) AS gross_profit
FROM gold_daily_sales GROUP BY category ORDER BY revenue DESC;

-- Q11: silver vs gold revenue reconciliation by day (expect 0 diff).
SELECT s.business_date,
       ROUND(SUM(s.revenue_pkr), 2) AS silver_revenue,
       g.revenue_pkr AS gold_revenue
FROM silver_orders s JOIN gold_daily_kpi g
  ON g.business_date = s.business_date
GROUP BY s.business_date
HAVING ABS(silver_revenue - gold_revenue) > 0.01;

-- Q12: freshness failures by day (rows loaded over 6 hours late).
SELECT business_date, COUNT(*) AS late_rows
FROM bronze_orders
WHERE (julianday(loaded_at) - julianday(order_ts)) * 24 > 6
GROUP BY business_date;
