WITH selected AS (
    SELECT order_key FROM tpch_corrected_source.orders
    WHERE
        order_date >= {month_start} AND order_date < {next_month_start}
        AND order_key <> 1575
    ORDER BY order_key
    LIMIT {order_limit}
)
UPDATE tpch_corrected_source.orders AS o
SET total_price = total_price + {delta}
FROM selected
WHERE o.order_key = selected.order_key
RETURNING o.order_key;
