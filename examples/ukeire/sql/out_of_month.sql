SELECT COUNT(*) AS outside_count
FROM {schema}.staged_order
WHERE
    delivery_id = {delivery_id}
    AND (order_date < {month_start} OR order_date >= {next_month_start});
