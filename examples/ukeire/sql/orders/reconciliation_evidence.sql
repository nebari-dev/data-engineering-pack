WITH {evaluated},

{violations},

checked AS (
    SELECT COUNT(*) AS checked_orders FROM evaluated
),

failed AS (
    SELECT COUNT(*) AS failed_orders FROM violations
),

examples AS (
    SELECT
        order_key,
        declared_total,
        calculated_total,
        missing_lines,
        discrepancy
    FROM violations
    ORDER BY order_key
    LIMIT {example_limit}
)

SELECT
    example.order_key,
    example.declared_total,
    example.calculated_total,
    example.missing_lines,
    example.discrepancy,
    checked.checked_orders,
    failed.failed_orders
FROM checked
CROSS JOIN failed
LEFT JOIN examples AS example ON TRUE
ORDER BY example.order_key;
