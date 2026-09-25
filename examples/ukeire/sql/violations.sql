WITH charges AS (
    SELECT
        o.order_key,
        o.declared_total,
        COUNT(l.line_number) = 0 AS missing_lines,
        SUM(
            TRUNC(
                TRUNC(l.extended_price * (1 - l.discount), 2) * (1 + l.tax),
                2
            )
        ) AS calculated_total
    FROM {schema}.staged_order AS o
    LEFT JOIN {schema}.staged_lineitem AS l
        ON o.delivery_id = l.delivery_id AND o.order_key = l.order_key
    WHERE o.delivery_id = {delivery_id}
    GROUP BY o.order_key, o.declared_total
)

SELECT
    order_key,
    declared_total,
    calculated_total,
    missing_lines,
    declared_total - calculated_total AS discrepancy
FROM charges
WHERE missing_lines OR declared_total IS DISTINCT FROM calculated_total
ORDER BY order_key
LIMIT {example_limit};
