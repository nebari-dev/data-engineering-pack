WITH latest_update AS (
    SELECT
        candidate_id,
        delivery_date,
        delivery_mode,
        check_status,
        affected_month,
        expected_revenue,
        candidate_revenue,
        revenue_delta,
        reason,
        checked_at,
        date_trunc('month', delivery_date)::DATE AS delivery_month
    FROM reliability_demo_dashboard.delivery_status
    ORDER BY checked_at DESC
    LIMIT 1
),

published_bounds AS (
    SELECT
        min(reporting_month) AS first_month,
        max(reporting_month) AS latest_month
    FROM reliability_demo_dashboard.sales_monthly
),

reporting_months AS (
    SELECT generate_series(
        coalesce(
            (SELECT first_month FROM published_bounds),
            DATE '1995-01-01'
        ),
        greatest(
            coalesce(
                (SELECT latest_month FROM published_bounds),
                DATE '1995-01-01'
            ),
            coalesce(
                (SELECT delivery_month FROM latest_update),
                DATE '1995-01-01'
            ),
            coalesce(
                (SELECT affected_month FROM latest_update),
                DATE '1995-01-01'
            )
        ),
        INTERVAL '1 month'
    )::DATE AS reporting_month
),

monthly AS (
    SELECT
        months.reporting_month,
        sales.revenue,
        sales.order_count,
        sales.line_count,
        CASE
            WHEN
                latest.check_status = 'hold'
                AND latest.delivery_month = months.reporting_month
                THEN 'blocked'
            WHEN sales.reporting_month IS NOT NULL THEN 'trusted'
            ELSE 'pending'
        END AS status
    FROM reporting_months AS months
    LEFT JOIN reliability_demo_dashboard.sales_monthly AS sales
        ON months.reporting_month = sales.reporting_month
    LEFT JOIN latest_update AS latest ON TRUE
),

monthly_json AS (
    SELECT
        jsonb_agg(
            jsonb_build_object(
                'month', to_char(reporting_month, 'Mon YYYY'),
                'monthKey', to_char(reporting_month, 'YYYY-MM'),
                'revenue', revenue,
                'orders', order_count,
                'lines', line_count,
                'status', status
            )
            ORDER BY reporting_month
        ) AS payload
    FROM monthly
),

recent_updates AS (
    SELECT
        jsonb_agg(
            jsonb_build_object(
                'candidateId', candidate_id,
                'deliveryDate', delivery_date,
                'deliveryPeriod', to_char(delivery_month, 'Mon YYYY'),
                'mode', delivery_mode,
                'status', check_status,
                'affectedPeriod', to_char(affected_month, 'Mon YYYY'),
                'checkedAt', checked_at
            )
            ORDER BY checked_at DESC
        ) AS payload
    FROM (
        SELECT
            candidate_id,
            delivery_date,
            delivery_mode,
            check_status,
            affected_month,
            checked_at,
            date_trunc('month', delivery_date)::DATE AS delivery_month
        FROM reliability_demo_dashboard.delivery_status
        ORDER BY checked_at DESC
        LIMIT 5
    ) AS recent
),

metrics AS (
    SELECT
        coalesce(round(sum(revenue), 2), 0) AS revenue,
        coalesce(sum(order_count), 0) AS orders,
        coalesce(sum(line_count), 0) AS line_items,
        max(reporting_month) AS published_through
    FROM reliability_demo_dashboard.sales_monthly
),

state AS (
    SELECT
        metrics.revenue,
        metrics.orders,
        metrics.line_items,
        metrics.published_through,
        latest.candidate_id,
        latest.delivery_date,
        latest.delivery_month,
        latest.delivery_mode,
        latest.check_status,
        latest.affected_month,
        latest.expected_revenue,
        latest.candidate_revenue,
        latest.revenue_delta,
        latest.reason,
        latest.checked_at,
        CASE
            WHEN latest.check_status = 'hold' THEN 'blocked'
            WHEN latest.check_status = 'pass' THEN 'trusted'
            ELSE 'waiting'
        END AS data_status,
        CASE
            WHEN latest.check_status = 'hold' THEN 'Latest update blocked before publication'
            WHEN latest.check_status = 'pass' THEN 'Trusted published data is current'
            ELSE 'Waiting for delivery data'
        END AS status_detail
    FROM metrics
    LEFT JOIN latest_update AS latest ON TRUE
)

SELECT
    jsonb_build_object(
        'generatedAt', now(),
        'title', 'Revenue Performance',
        'dataStatus', data_status,
        'statusDetail', status_detail,
        'filters', jsonb_build_object(
            'dateRange', 'Jan 1995 to Dec 1995',
            'region', 'All',
            'segment', 'All'
        ),
        'metrics', jsonb_build_object(
            'revenue', revenue,
            'orders', orders,
            'lines', line_items,
            'publishedThrough', to_char(published_through, 'Mon YYYY')
        ),
        'latestUpdate', jsonb_build_object(
            'candidateId', candidate_id,
            'deliveryDate', delivery_date,
            'deliveryPeriod', to_char(delivery_month, 'Mon YYYY'),
            'mode', delivery_mode,
            'status', check_status,
            'affectedPeriod', to_char(affected_month, 'Mon YYYY'),
            'expectedRevenue', expected_revenue,
            'proposedRevenue', candidate_revenue,
            'revenueDelta', revenue_delta,
            'reason', reason,
            'checkedAt', checked_at
        ),
        'monthlyRevenue', coalesce((SELECT monthly_json.payload FROM monthly_json), '[]'::JSONB),
        'recentUpdates', coalesce((SELECT recent_updates.payload FROM recent_updates), '[]'::JSONB)
    )::TEXT
FROM state;
