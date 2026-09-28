SELECT
    order_key,
    order_date,
    total_price AS declared_total
FROM {source_schema}.orders
WHERE order_date >= {month_start} AND order_date < {next_month_start}
ORDER BY order_key;
