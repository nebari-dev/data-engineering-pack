SELECT
    candidate_id,
    check_status,
    affected_month,
    reason
FROM reliability_demo.process_delivery(
    date '1995-11-30',
    'good',
    'baseline-through-november'
);
