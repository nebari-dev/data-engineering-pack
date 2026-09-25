SELECT
    0 AS key_kind,
    o.order_key,
    NULL::INTEGER AS line_number
FROM {schema}.staged_order AS o
WHERE o.delivery_id = {delivery_id}

UNION ALL

SELECT
    1 AS key_kind,
    l.order_key,
    l.line_number
FROM {schema}.staged_lineitem AS l
WHERE l.delivery_id = {delivery_id}

ORDER BY key_kind, order_key, line_number;
