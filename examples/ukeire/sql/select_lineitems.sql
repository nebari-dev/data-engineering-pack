SELECT
    l.order_key,
    l.line_number,
    l.extended_price,
    l.discount,
    l.tax
FROM {source_schema}.lineitem AS l
INNER JOIN {orders_schema}.orders AS o ON l.order_key = o.order_key
WHERE o.order_date >= {month_start} AND o.order_date < {next_month_start}
ORDER BY l.order_key, l.line_number;
