WITH charges AS (
    SELECT
        o.order_key,
        o.declared_total,
        COUNT(l.line_number) = 0 AS missing_lines,
        SUM(
            tpch.line_item_total_amount(l.extended_price, l.discount, l.tax)
        ) AS calculated_total
    FROM {schema}.staged_order AS o
    LEFT JOIN {schema}.staged_lineitem AS l
        ON o.delivery_id = l.delivery_id AND o.order_key = l.order_key
    WHERE o.delivery_id = {delivery_id}
    GROUP BY o.order_key, o.declared_total
),

violations AS (
    SELECT
        order_key,
        declared_total,
        calculated_total,
        missing_lines,
        declared_total - calculated_total AS discrepancy
    FROM charges
    WHERE missing_lines OR declared_total IS DISTINCT FROM calculated_total
),

summary AS (
    SELECT
        (
            SELECT COUNT(*)
            FROM {schema}.staged_order
            WHERE delivery_id = {delivery_id}
        ) AS checked_orders,
        (SELECT COUNT(*) FROM violations) AS failed_orders
),

examples AS (
    SELECT * FROM violations
    ORDER BY order_key
    LIMIT {example_limit}
)

SELECT
    example.order_key,
    example.declared_total,
    example.calculated_total,
    example.missing_lines,
    example.discrepancy,
    summary.checked_orders,
    summary.failed_orders
FROM summary
LEFT JOIN examples AS example ON TRUE
ORDER BY example.order_key;
