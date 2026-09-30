SELECT
    (
        SELECT delivery_id FROM {schema}.publication
        WHERE reporting_month = {reporting_month}
    ) AS delivery_id,
    (SELECT count(*) FROM {schema}.delivery) AS deliveries,
    (
        SELECT count(*) FROM {schema}.accepted_order AS o
        WHERE
            o.order_date >= {reporting_month}
            AND o.order_date < {reporting_month} + INTERVAL '1 month'
    ) AS orders;
