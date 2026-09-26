BEGIN;

UPDATE tpch_current.orders AS current_order
SET total_price = corrected.total_price
FROM (
    SELECT
        raw_line.order_key,
        SUM(
            tpch.line_item_total_amount(
                raw_line.extended_price,
                COALESCE(correction.new_discount, raw_line.discount),
                raw_line.tax
            )
        ) AS total_price
    FROM tpch_raw.lineitem AS raw_line
    LEFT JOIN tpch_raw.late_correction AS correction
        ON
            raw_line.order_key = correction.order_key
            AND raw_line.line_number = correction.line_number
    WHERE
        raw_line.order_key IN (
            SELECT changed.order_key
            FROM tpch_raw.late_correction AS changed
        )
    GROUP BY raw_line.order_key
) AS corrected
WHERE current_order.order_key = corrected.order_key;

COMMIT;
