CREATE SCHEMA IF NOT EXISTS reliability_demo;
CREATE SCHEMA IF NOT EXISTS reliability_demo_dashboard;

DO $$
DECLARE
    reader_password text := current_setting('reliability_demo.reader_password', true);
BEGIN
    IF reader_password IS NULL OR reader_password = '' THEN
        RAISE EXCEPTION 'reliability_demo.reader_password setting is required';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'superset_reader'
    ) THEN
        EXECUTE format(
            'CREATE ROLE superset_reader LOGIN PASSWORD %L',
            reader_password
        );
    END IF;

    EXECUTE format('ALTER ROLE superset_reader PASSWORD %L', reader_password);
END $$;

REVOKE CREATE ON SCHEMA public FROM public;
GRANT CONNECT ON DATABASE reliability TO superset_reader;

CREATE OR REPLACE VIEW reliability_demo.source_orders AS
SELECT
    order_key,
    customer_key,
    order_date
FROM reliability_demo_fixture.orders;

CREATE OR REPLACE VIEW reliability_demo.source_lineitem AS
SELECT
    order_key,
    line_number,
    quantity,
    extended_price,
    discount
FROM reliability_demo_fixture.lineitem;

CREATE OR REPLACE VIEW reliability_demo.source_late_correction AS
SELECT
    order_key,
    line_number,
    new_discount
FROM reliability_demo_fixture.late_correction;

CREATE OR REPLACE VIEW reliability_demo.source_expected_monthly AS
SELECT
    scenario,
    month AS expected_month,
    order_count,
    line_count,
    units,
    revenue
FROM reliability_demo_fixture.expected_monthly;

CREATE TABLE IF NOT EXISTS reliability_demo.candidate_sales_monthly (
    candidate_id text NOT NULL,
    delivery_date date NOT NULL,
    delivery_mode text NOT NULL,
    reporting_month date NOT NULL,
    order_count integer NOT NULL,
    line_count integer NOT NULL,
    units numeric NOT NULL,
    revenue numeric NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (candidate_id, reporting_month)
);

CREATE TABLE IF NOT EXISTS reliability_demo.published_sales_monthly (
    reporting_month date PRIMARY KEY,
    order_count integer NOT NULL,
    line_count integer NOT NULL,
    units numeric NOT NULL,
    revenue numeric NOT NULL,
    source_candidate_id text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS reliability_demo.delivery_check_result (
    candidate_id text PRIMARY KEY,
    delivery_date date NOT NULL,
    delivery_mode text NOT NULL,
    check_status text NOT NULL CHECK (check_status IN ('pass', 'hold')),
    affected_month date,
    expected_revenue numeric,
    candidate_revenue numeric,
    revenue_delta numeric,
    reason text NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION reliability_demo.process_delivery(
    requested_delivery_date date,
    requested_mode text,
    requested_candidate_id text DEFAULT NULL
) RETURNS TABLE (
    candidate_id text,
    check_status text,
    affected_month date,
    reason text
)
LANGUAGE plpgsql
AS $$
DECLARE
    current_candidate_id text;
    apply_correction boolean;
    correction_start_date date;
    expected_scenario text;
    first_mismatch record;
    has_mismatch boolean;
    published_horizon date;
    requested_delivery_month date;
BEGIN
    IF requested_mode NOT IN ('good', 'bad') THEN
        RAISE EXCEPTION 'Mode must be good or bad';
    END IF;

    IF requested_delivery_date <> (
        date_trunc('month', requested_delivery_date)::date
        + interval '1 month'
        - interval '1 day'
    )::date THEN
        RAISE EXCEPTION 'Delivery date must be month end';
    END IF;

    requested_delivery_month := date_trunc('month', requested_delivery_date)::date;

    SELECT max(published.reporting_month)
      INTO published_horizon
      FROM reliability_demo.published_sales_monthly AS published;

    IF
        published_horizon IS NOT NULL
        AND requested_delivery_month < published_horizon
    THEN
        RAISE EXCEPTION
            'Delivery month % is older than published horizon %',
            requested_delivery_month,
            published_horizon;
    END IF;

    SELECT min(orders.order_date)
      INTO correction_start_date
      FROM reliability_demo.source_late_correction AS correction
      JOIN reliability_demo.source_lineitem AS lineitem
        ON lineitem.order_key = correction.order_key
       AND lineitem.line_number = correction.line_number
      JOIN reliability_demo.source_orders AS orders
        ON orders.order_key = lineitem.order_key;

    IF requested_mode = 'bad'
        AND (
            correction_start_date IS NULL
            OR requested_delivery_date < correction_start_date
        ) THEN
        RAISE EXCEPTION 'Bad candidate requires correction period coverage';
    END IF;

    current_candidate_id := coalesce(
        requested_candidate_id,
        requested_mode || '-' || to_char(requested_delivery_date, 'YYYYMMDD')
    );
    apply_correction := requested_mode = 'good'
        AND correction_start_date IS NOT NULL
        AND requested_delivery_date >= correction_start_date;
    expected_scenario := CASE
        WHEN
            correction_start_date IS NOT NULL
            AND requested_delivery_date >= correction_start_date
            THEN 'corrected'
        ELSE 'baseline'
    END;

    DELETE FROM reliability_demo.delivery_check_result
     WHERE delivery_check_result.candidate_id = current_candidate_id;
    DELETE FROM reliability_demo.candidate_sales_monthly
     WHERE candidate_sales_monthly.candidate_id = current_candidate_id;

    INSERT INTO reliability_demo.candidate_sales_monthly (
        candidate_id,
        delivery_date,
        delivery_mode,
        reporting_month,
        order_count,
        line_count,
        units,
        revenue
    )
    SELECT
        current_candidate_id,
        requested_delivery_date,
        requested_mode,
        date_trunc('month', orders.order_date)::date,
        count(DISTINCT orders.order_key)::integer,
        count(lineitem.order_key)::integer,
        coalesce(sum(lineitem.quantity), 0),
        round(
            coalesce(sum(
                lineitem.extended_price * (
                    1 - CASE
                        WHEN apply_correction
                            AND correction.order_key IS NOT NULL
                            THEN correction.new_discount
                        ELSE lineitem.discount
                    END
                )
            ), 0),
            2
        )
    FROM reliability_demo.source_orders AS orders
    JOIN reliability_demo.source_lineitem AS lineitem
      ON orders.order_key = lineitem.order_key
    LEFT JOIN reliability_demo.source_late_correction AS correction
      ON lineitem.order_key = correction.order_key
     AND lineitem.line_number = correction.line_number
    WHERE orders.order_date <= requested_delivery_date
    GROUP BY date_trunc('month', orders.order_date)::date;

    SELECT
        expected.expected_month AS affected_month,
        expected.revenue AS expected_revenue,
        candidate.revenue AS candidate_revenue,
        candidate.revenue - expected.revenue AS revenue_delta
      INTO first_mismatch
      FROM reliability_demo.source_expected_monthly AS expected
      LEFT JOIN reliability_demo.candidate_sales_monthly AS candidate
        ON candidate.reporting_month = expected.expected_month
       AND candidate.candidate_id = current_candidate_id
     WHERE expected.scenario = expected_scenario
       AND expected.expected_month <= date_trunc('month', requested_delivery_date)::date
       AND (
           candidate.reporting_month IS NULL
           OR candidate.order_count IS DISTINCT FROM expected.order_count
           OR candidate.line_count IS DISTINCT FROM expected.line_count
           OR candidate.units IS DISTINCT FROM expected.units
           OR candidate.revenue IS DISTINCT FROM expected.revenue
       )
     ORDER BY expected.expected_month
     LIMIT 1;

    has_mismatch := FOUND;

    IF NOT has_mismatch THEN
        INSERT INTO reliability_demo.delivery_check_result (
            candidate_id,
            delivery_date,
            delivery_mode,
            check_status,
            reason
        ) VALUES (
            current_candidate_id,
            requested_delivery_date,
            requested_mode,
            'pass',
            'Candidate matches expected monthly revenue and row counts'
        );

        DELETE FROM reliability_demo.published_sales_monthly;
        INSERT INTO reliability_demo.published_sales_monthly (
            reporting_month,
            order_count,
            line_count,
            units,
            revenue,
            source_candidate_id
        )
        SELECT
            candidate.reporting_month,
            candidate.order_count,
            candidate.line_count,
            candidate.units,
            candidate.revenue,
            candidate.candidate_id
          FROM reliability_demo.candidate_sales_monthly AS candidate
         WHERE candidate.candidate_id = current_candidate_id;
    ELSE
        INSERT INTO reliability_demo.delivery_check_result (
            candidate_id,
            delivery_date,
            delivery_mode,
            check_status,
            affected_month,
            expected_revenue,
            candidate_revenue,
            revenue_delta,
            reason
        ) VALUES (
            current_candidate_id,
            requested_delivery_date,
            requested_mode,
            'hold',
            first_mismatch.affected_month,
            first_mismatch.expected_revenue,
            first_mismatch.candidate_revenue,
            first_mismatch.revenue_delta,
            'Candidate differs from expected monthly result. Published dashboard remains on last trusted data'
        );
    END IF;

    RETURN QUERY
    SELECT
        result.candidate_id,
        result.check_status,
        result.affected_month,
        result.reason
      FROM reliability_demo.delivery_check_result AS result
     WHERE result.candidate_id = current_candidate_id;
END;
$$;

CREATE OR REPLACE VIEW reliability_demo_dashboard.sales_monthly AS
SELECT
    reporting_month,
    order_count,
    line_count,
    units,
    revenue,
    source_candidate_id,
    published_at,
    'trusted'::text AS contract_status
FROM reliability_demo.published_sales_monthly;

CREATE OR REPLACE VIEW reliability_demo_dashboard.delivery_status AS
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
    checked_at
FROM reliability_demo.delivery_check_result;

GRANT USAGE ON SCHEMA reliability_demo_dashboard TO superset_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA reliability_demo_dashboard TO superset_reader;
