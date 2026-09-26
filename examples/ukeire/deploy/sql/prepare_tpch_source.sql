CREATE SCHEMA tpch_corrected_source;
SET search_path TO tpch_raw, pg_catalog;

CREATE TABLE tpch_corrected_source.orders AS
SELECT
    order_key,
    order_date,
    total_price
FROM orders;

CREATE TABLE tpch_corrected_source.lineitem AS
SELECT
    order_key,
    line_number,
    extended_price,
    discount,
    tax
FROM lineitem;

SET search_path TO tpch_corrected_source, tpch_raw, pg_catalog;

ALTER TABLE orders
ADD PRIMARY KEY (order_key),
ALTER COLUMN order_date SET NOT NULL,
ALTER COLUMN total_price SET NOT NULL;

ALTER TABLE lineitem
ADD PRIMARY KEY (order_key, line_number),
ADD FOREIGN KEY (order_key) REFERENCES orders (order_key),
ALTER COLUMN extended_price SET NOT NULL,
ALTER COLUMN discount SET NOT NULL,
ALTER COLUMN tax SET NOT NULL,
ADD CHECK (extended_price >= 0),
ADD CHECK (discount BETWEEN 0 AND 1),
ADD CHECK (tax BETWEEN 0 AND 1);

CREATE VIEW line_totals AS
SELECT
    order_key,
    count(*) AS line_count,
    sum(trunc(trunc(extended_price * (1 - discount), 2) * (1 + tax), 2)) AS total_price
FROM lineitem
GROUP BY order_key;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM orders) THEN
        RAISE EXCEPTION 'Source contains no orders';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM orders
        LEFT JOIN line_totals AS totals
            ON totals.order_key = orders.order_key
        WHERE totals.line_count IS NULL
            OR orders.total_price IS DISTINCT FROM totals.total_price
    ) THEN
        RAISE EXCEPTION 'Original order totals do not reconcile';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM late_correction
        GROUP BY order_key, line_number
        HAVING count(*) > 1
    ) OR NOT EXISTS (
        SELECT 1 FROM late_correction
    ) THEN
        RAISE EXCEPTION 'Expected distinct correction records';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM late_correction AS correction
        LEFT JOIN lineitem
            ON lineitem.order_key = correction.order_key
            AND lineitem.line_number = correction.line_number
        WHERE lineitem.line_number IS NULL
            OR lineitem.discount IS DISTINCT FROM correction.old_discount
            OR correction.new_discount IS NULL
            OR correction.new_discount NOT BETWEEN 0 AND 1
            OR correction.new_discount = correction.old_discount
    ) THEN
        RAISE EXCEPTION 'Correction does not match original line';
    END IF;
END $$;

UPDATE lineitem
SET discount = correction.new_discount
FROM late_correction AS correction
WHERE
    lineitem.order_key = correction.order_key
    AND lineitem.line_number = correction.line_number;

UPDATE orders
SET total_price = totals.total_price
FROM line_totals AS totals
WHERE
    orders.order_key = totals.order_key
    AND orders.order_key IN (
        SELECT order_key FROM late_correction
    );

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM orders
        LEFT JOIN line_totals AS totals
            ON totals.order_key = orders.order_key
        WHERE totals.line_count IS NULL
            OR orders.total_price IS DISTINCT FROM totals.total_price
    ) THEN
        RAISE EXCEPTION 'Corrected order totals do not reconcile';
    END IF;
END $$;
