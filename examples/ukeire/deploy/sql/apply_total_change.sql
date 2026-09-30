BEGIN;

-- Bundled source correction declares total before matching line change arrives.
UPDATE tpch_current.orders
SET total_price = 237999.69
WHERE order_key = 1575;

COMMIT;
