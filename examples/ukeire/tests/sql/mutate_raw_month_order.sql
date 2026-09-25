WITH selected AS (
    SELECT order_key
    FROM tpch_raw.orders
    WHERE order_date >= {month_start} AND order_date < {next_month_start}
    ORDER BY order_key
    LIMIT 1
)
UPDATE tpch_raw.orders AS o
SET total_price = total_price + {delta}
FROM selected
WHERE o.order_key = selected.order_key;
