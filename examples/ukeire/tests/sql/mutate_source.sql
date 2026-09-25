UPDATE tpch_raw.orders SET total_price = total_price + {delta}
WHERE order_key = 1575;
