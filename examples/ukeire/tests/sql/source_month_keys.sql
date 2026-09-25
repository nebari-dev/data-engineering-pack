SELECT
    0 AS key_kind,
    o.order_key,
    NULL::INTEGER AS line_number
FROM {orders_schema}.orders AS o
WHERE o.order_date >= {month_start} AND o.order_date < {next_month_start}

UNION ALL

SELECT
    1 AS key_kind,
    l.order_key,
    l.line_number
FROM {lines_schema}.lineitem AS l
INNER JOIN {orders_schema}.orders AS o ON l.order_key = o.order_key
WHERE o.order_date >= {month_start} AND o.order_date < {next_month_start}

ORDER BY key_kind, order_key, line_number;
