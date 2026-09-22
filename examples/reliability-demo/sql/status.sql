SELECT
    candidate_id,
    delivery_date,
    delivery_mode,
    check_status,
    affected_month,
    expected_revenue,
    candidate_revenue,
    revenue_delta,
    reason
FROM reliability_demo_dashboard.delivery_status
ORDER BY checked_at DESC;

SELECT
    reporting_month,
    revenue,
    order_count,
    line_count,
    contract_status,
    source_candidate_id
FROM reliability_demo_dashboard.sales_monthly
ORDER BY reporting_month DESC
LIMIT 6;
