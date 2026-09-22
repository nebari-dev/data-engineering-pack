CREATE SCHEMA IF NOT EXISTS reliability_demo;
CREATE SCHEMA IF NOT EXISTS reliability_demo_dashboard;

DO $$
DECLARE
    owner_password text := current_setting('reliability_demo.owner_password', true);
    reader_password text := current_setting('reliability_demo.reader_password', true);
BEGIN
    IF owner_password IS NULL OR owner_password = ''
        OR reader_password IS NULL OR reader_password = '' THEN
        RAISE EXCEPTION 'Demo store passwords are required';
    END IF;

    EXECUTE format('ALTER ROLE reliability_owner PASSWORD %L', owner_password);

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
    correction_available_date constant date := date '1995-12-31';
    expected_scenario text;
    validation_failure record;
    existing_delivery record;
    published_horizon date;
    requested_delivery_month date;
BEGIN
    IF requested_delivery_date IS NULL THEN
        RAISE EXCEPTION 'Delivery date is required';
    END IF;

    IF requested_mode IS NULL OR requested_mode NOT IN ('good', 'bad') THEN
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
    current_candidate_id := coalesce(
        nullif(btrim(requested_candidate_id), ''),
        requested_mode || '-' || to_char(requested_delivery_date, 'YYYYMMDD')
    );

    PERFORM pg_advisory_xact_lock(
        hashtext(current_database()),
        hashtext('reliability_demo.process_delivery')
    );

    SELECT
        result.delivery_date,
        result.delivery_mode
      INTO existing_delivery
      FROM reliability_demo.delivery_check_result AS result
     WHERE result.candidate_id = current_candidate_id;

    IF FOUND THEN
        IF
            existing_delivery.delivery_date IS DISTINCT FROM requested_delivery_date
            OR existing_delivery.delivery_mode IS DISTINCT FROM requested_mode
        THEN
            RAISE EXCEPTION 'Candidate identity % already belongs to another delivery', current_candidate_id;
        END IF;

        RETURN QUERY
        SELECT
            result.candidate_id,
            result.check_status,
            result.affected_month,
            result.reason
          FROM reliability_demo.delivery_check_result AS result
         WHERE result.candidate_id = current_candidate_id;
        RETURN;
    END IF;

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

    IF requested_mode = 'bad'
        AND requested_delivery_date < correction_available_date THEN
        RAISE EXCEPTION 'Bad candidate requires correction period coverage';
    END IF;

    apply_correction := requested_mode = 'good'
        AND requested_delivery_date >= correction_available_date;
    expected_scenario := CASE
        WHEN requested_delivery_date >= correction_available_date THEN 'corrected'
        ELSE 'baseline'
    END;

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

    WITH expected_scope AS (
        SELECT *
          FROM reliability_demo.source_expected_monthly AS expected
         WHERE expected.scenario = expected_scenario
           AND expected.expected_month <= requested_delivery_month
    ),
    candidate_scope AS (
        SELECT *
          FROM reliability_demo.candidate_sales_monthly AS candidate
         WHERE candidate.candidate_id = current_candidate_id
    ),
    failures AS (
        SELECT
            coalesce(expected.expected_month, candidate.reporting_month) AS affected_month,
            expected.revenue AS expected_revenue,
            candidate.revenue AS candidate_revenue,
            candidate.revenue - expected.revenue AS revenue_delta,
            CASE
                WHEN expected.expected_month IS NULL
                    THEN 'Candidate contains month without expected result'
                WHEN candidate.reporting_month IS NULL
                    THEN 'Expected month is missing from candidate'
                ELSE 'Candidate differs from expected monthly result'
            END AS reason
          FROM expected_scope AS expected
          FULL OUTER JOIN candidate_scope AS candidate
            ON candidate.reporting_month = expected.expected_month
         WHERE expected.expected_month IS NULL
            OR candidate.reporting_month IS NULL
            OR candidate.order_count IS DISTINCT FROM expected.order_count
            OR candidate.line_count IS DISTINCT FROM expected.line_count
            OR candidate.units IS DISTINCT FROM expected.units
            OR candidate.revenue IS DISTINCT FROM expected.revenue
        UNION ALL
        SELECT
            requested_delivery_month,
            NULL::numeric,
            NULL::numeric,
            NULL::numeric,
            'No expected result covers delivery month'
        WHERE NOT EXISTS (
            SELECT 1
            FROM expected_scope
            WHERE expected_month = requested_delivery_month
        )
    )
    SELECT *
      INTO validation_failure
      FROM failures
     ORDER BY affected_month
     LIMIT 1;

    IF NOT FOUND THEN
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
            validation_failure.affected_month,
            validation_failure.expected_revenue,
            validation_failure.candidate_revenue,
            validation_failure.revenue_delta,
            validation_failure.reason || '. Published dashboard remains on last trusted data'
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
