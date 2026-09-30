BEGIN;

UPDATE tpch_current.lineitem AS current_item
SET discount = correction.new_discount
FROM tpch_raw.late_correction AS correction
WHERE
    current_item.order_key = correction.order_key
    AND current_item.line_number = correction.line_number;

COMMIT;
