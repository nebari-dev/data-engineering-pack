-- Custom orders
CREATE SCHEMA tpch_raw;

CREATE TABLE tpch_raw.orders (
    order_key INTEGER PRIMARY KEY,
    order_date DATE NOT NULL,
    total_price NUMERIC(12, 2) NOT NULL
);

CREATE TABLE tpch_raw.lineitem (
    order_key INTEGER NOT NULL REFERENCES tpch_raw.orders (order_key),
    line_number INTEGER NOT NULL,
    extended_price NUMERIC(12, 2) NOT NULL,
    discount NUMERIC(4, 2) NOT NULL,
    tax NUMERIC(4, 2) NOT NULL,
    PRIMARY KEY (order_key, line_number)
);

CREATE TABLE tpch_raw.late_correction (
    order_key INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    old_discount NUMERIC(4, 2) NOT NULL,
    new_discount NUMERIC(4, 2) NOT NULL,
    PRIMARY KEY (order_key, line_number),
    FOREIGN KEY (order_key, line_number)
    REFERENCES tpch_raw.lineitem (order_key, line_number)
);

CREATE TEMP TABLE fixture_month (
    month_number INTEGER PRIMARY KEY,
    order_count INTEGER NOT NULL,
    line_count INTEGER NOT NULL
);

INSERT INTO fixture_month (month_number, order_count, line_count)
VALUES
(1, 165, 644),
(2, 172, 696),
(3, 181, 687),
(4, 174, 696),
(5, 195, 780),
(6, 166, 708),
(7, 199, 796),
(8, 179, 723),
(9, 176, 725),
(10, 188, 785),
(11, 192, 778),
(12, 217, 846);

WITH month_offsets AS (
    SELECT
        month_number,
        order_count,
        SUM(order_count) OVER (ORDER BY month_number) - order_count AS preceding_orders
    FROM fixture_month
)

INSERT INTO tpch_raw.orders (order_key, order_date, total_price)
SELECT
    m.preceding_orders + orders.order_number AS order_key,
    CASE
        WHEN m.preceding_orders + orders.order_number = 1575 THEN DATE '1995-09-13'
        ELSE MAKE_DATE(1995, m.month_number, 1) + (orders.order_number - 1) % 28
    END AS order_date,
    0 AS total_price
FROM month_offsets AS m
CROSS JOIN LATERAL GENERATE_SERIES(1, m.order_count) AS orders (order_number);

WITH month_offsets AS (
    SELECT
        month_number,
        order_count,
        line_count,
        SUM(order_count) OVER (ORDER BY month_number) - order_count AS preceding_orders
    FROM fixture_month
)

INSERT INTO tpch_raw.lineitem (order_key, line_number, extended_price, discount, tax)
SELECT
    m.preceding_orders + orders.order_number AS order_key,
    item_numbers.line_number,
    CASE
        WHEN m.preceding_orders + orders.order_number = 1575
            THEN
                CASE item_numbers.line_number
                    WHEN 1 THEN 53765.00
                    WHEN 2 THEN 60000.00
                    WHEN 3 THEN 60000.00
                    ELSE 67460.59
                END
        ELSE 100 + (m.preceding_orders + orders.order_number + item_numbers.line_number) % 20
    END AS extended_price,
    CASE
        WHEN
            m.preceding_orders + orders.order_number = 1575
            AND item_numbers.line_number = 1 THEN 0.05
        ELSE 0
    END AS discount,
    0 AS tax
FROM month_offsets AS m
CROSS JOIN LATERAL GENERATE_SERIES(1, m.order_count) AS orders (order_number)
CROSS JOIN LATERAL GENERATE_SERIES(
    1,
    m.line_count / m.order_count
    + CASE WHEN orders.order_number <= m.line_count % m.order_count THEN 1 ELSE 0 END
) AS item_numbers (line_number);

UPDATE tpch_raw.orders AS orders
SET
    total_price = CASE
        WHEN orders.order_key = 1575 THEN 238537.34
        ELSE totals.extended_price
    END
FROM (
    SELECT
        order_key,
        SUM(extended_price) AS extended_price
    FROM tpch_raw.lineitem
    GROUP BY order_key
) AS totals
WHERE orders.order_key = totals.order_key;

INSERT INTO tpch_raw.late_correction (order_key, line_number, old_discount, new_discount)
VALUES (1575, 1, 0.05, 0.06);
