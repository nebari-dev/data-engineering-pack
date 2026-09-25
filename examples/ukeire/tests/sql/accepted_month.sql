SELECT
    (
        SELECT jsonb_agg(to_jsonb(o) ORDER BY o.order_key)
        FROM {schema}.accepted_order AS o
        INNER JOIN {schema}.publication AS p ON o.delivery_id = p.delivery_id
        WHERE p.reporting_month = {reporting_month}
    ),
    (
        SELECT jsonb_agg(to_jsonb(l) ORDER BY l.order_key, l.line_number)
        FROM {schema}.accepted_lineitem AS l
        INNER JOIN {schema}.publication AS p ON l.delivery_id = p.delivery_id
        WHERE p.reporting_month = {reporting_month}
    );
