UPDATE tpch_current.lineitem
SET extended_price = 0.05, discount = 0.10, tax = 0.20
WHERE order_key = 1575;

UPDATE tpch_current.orders
SET
    total_price = (
        SELECT COUNT(*) * {declared_per_line}
        FROM tpch_current.lineitem
        WHERE order_key = 1575
    )
WHERE order_key = 1575;
