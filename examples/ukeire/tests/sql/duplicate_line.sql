INSERT INTO {schema}.staged_lineitem
SELECT * FROM {schema}.staged_lineitem
WHERE delivery_id = {delivery_id}
ORDER BY order_key, line_number
LIMIT 1;
