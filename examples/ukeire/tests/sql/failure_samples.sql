UPDATE tpch_current.orders
SET total_price = total_price + 1
WHERE order_key IN (
    SELECT order_key
    FROM tpch_current.orders
    WHERE
        order_date >= DATE '1995-09-01'
        AND order_date < DATE '1995-10-01'
    ORDER BY order_key
    LIMIT 12
);
