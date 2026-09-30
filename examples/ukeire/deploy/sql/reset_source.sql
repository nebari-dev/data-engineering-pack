BEGIN;

DELETE FROM tpch_current.lineitem;
DELETE FROM tpch_current.orders;

INSERT INTO tpch_current.orders (order_key, order_date, total_price)
SELECT
    order_key,
    order_date,
    total_price
FROM tpch_raw.orders;

INSERT INTO tpch_current.lineitem (
    order_key, line_number, extended_price, discount, tax
)
SELECT
    order_key,
    line_number,
    extended_price,
    discount,
    tax
FROM tpch_raw.lineitem;

COMMIT;
