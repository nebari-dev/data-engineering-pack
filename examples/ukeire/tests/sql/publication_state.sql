SELECT
    p.delivery_id,
    (SELECT count(*) FROM {schema}.delivery) AS deliveries,
    (
        SELECT count(*) FROM {schema}.accepted_order AS o
        WHERE
            o.order_date >= p.reporting_month
            AND o.order_date < p.reporting_month + INTERVAL '1 month'
    ) AS orders
FROM {schema}.publication AS p
WHERE p.reporting_month = {reporting_month};
