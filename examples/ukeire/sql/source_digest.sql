SELECT
    source_kind,
    row_hash
FROM (
    SELECT
        0 AS source_kind,
        sha256(convert_to(
            jsonb_build_array(order_key, order_date, total_price)::TEXT, 'UTF8'
        )) AS row_hash
    FROM {source_schema}.orders
    WHERE order_date >= {month_start} AND order_date < {next_month_start}

    UNION ALL

    SELECT
        1 AS source_kind,
        sha256(convert_to(
            jsonb_build_array(
                l.order_key, l.line_number, l.extended_price, l.discount, l.tax
            )::TEXT,
            'UTF8'
        )) AS row_hash
    FROM {source_schema}.lineitem AS l
    INNER JOIN {source_schema}.orders AS o ON l.order_key = o.order_key
    WHERE o.order_date >= {month_start} AND o.order_date < {next_month_start}
) AS source_rows
ORDER BY source_kind, row_hash;
