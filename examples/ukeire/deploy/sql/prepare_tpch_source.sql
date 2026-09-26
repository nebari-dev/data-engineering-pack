CREATE SCHEMA tpch_current;

CREATE TABLE tpch_current.orders AS
SELECT
    order_key,
    order_date,
    total_price
FROM tpch_raw.orders;

CREATE TABLE tpch_current.lineitem AS
SELECT
    order_key,
    line_number,
    extended_price,
    discount,
    tax
FROM tpch_raw.lineitem;

ALTER TABLE tpch_current.orders
ADD PRIMARY KEY (order_key),
ALTER COLUMN order_date SET NOT NULL,
ALTER COLUMN total_price SET NOT NULL;

ALTER TABLE tpch_current.lineitem
ADD PRIMARY KEY (order_key, line_number),
ADD FOREIGN KEY (order_key) REFERENCES tpch_current.orders (order_key),
ALTER COLUMN extended_price SET NOT NULL,
ALTER COLUMN discount SET NOT NULL,
ALTER COLUMN tax SET NOT NULL,
ADD CHECK (extended_price >= 0),
ADD CHECK (discount BETWEEN 0 AND 1),
ADD CHECK (tax BETWEEN 0 AND 1);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM tpch_raw.orders) THEN
        RAISE EXCEPTION 'Source contains no orders';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM tpch_raw.orders AS o
        LEFT JOIN (
            SELECT order_key,
                SUM(tpch.line_item_total_amount(extended_price, discount, tax)) AS total_price
            FROM tpch_raw.lineitem
            GROUP BY order_key
        ) AS totals ON totals.order_key = o.order_key
        WHERE o.total_price IS DISTINCT FROM totals.total_price
    ) THEN
        RAISE EXCEPTION 'Original order totals do not reconcile';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM tpch_raw.late_correction)
        OR EXISTS (
            SELECT 1 FROM tpch_raw.late_correction
            GROUP BY order_key, line_number HAVING COUNT(*) > 1
        )
        OR EXISTS (
            SELECT 1
            FROM tpch_raw.late_correction AS correction
            LEFT JOIN tpch_raw.lineitem AS line
                ON line.order_key = correction.order_key
                AND line.line_number = correction.line_number
            WHERE line.line_number IS NULL
                OR line.discount IS DISTINCT FROM correction.old_discount
                OR correction.new_discount IS NULL
                OR correction.new_discount NOT BETWEEN 0 AND 1
                OR correction.new_discount = correction.old_discount
        ) THEN
        RAISE EXCEPTION 'Correction records do not match original lines';
    END IF;
END $$;
