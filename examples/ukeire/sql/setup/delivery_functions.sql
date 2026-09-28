CREATE FUNCTION {schema}.register_delivery(
    new_delivery_id UUID, new_reporting_month DATE,
    new_input_digest TEXT, new_execution_digest TEXT
) RETURNS SETOF {schema}.delivery -- noqa: CP05
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM {schema}.staged_order
        WHERE delivery_id = new_delivery_id
            AND (
                order_date < new_reporting_month
                OR order_date >= new_reporting_month + INTERVAL '1 month'
            )
    ) THEN
        RAISE EXCEPTION 'Staged order falls outside delivery month';
    END IF;

    RETURN QUERY INSERT INTO {schema}.delivery (
        delivery_id, reporting_month, input_digest, execution_digest
    ) VALUES (
        new_delivery_id, new_reporting_month, new_input_digest, new_execution_digest
    ) RETURNING *;
END;
$$;

CREATE FUNCTION {schema}.bind_request(
    new_airflow_instance_id UUID, new_request_key TEXT,
    new_reporting_month DATE, target_delivery_id UUID
) RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM {schema}.delivery
        WHERE delivery_id = target_delivery_id
            AND reporting_month = new_reporting_month
    ) THEN
        RAISE EXCEPTION 'Request month does not match registered delivery';
    END IF;

    INSERT INTO {schema}.delivery_request (
        airflow_instance_id, request_key, reporting_month, delivery_id
    ) VALUES (
        new_airflow_instance_id, new_request_key,
        new_reporting_month, target_delivery_id
    );
END;
$$;

CREATE FUNCTION {schema}.publish_delivery(target_delivery_id UUID)
RETURNS SETOF {schema}.delivery -- noqa: CP05
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    current_status TEXT;
    current_report JSONB;
    publication_changed BOOLEAN;
BEGIN
    SELECT d.status, d.report INTO current_status, current_report
    FROM {schema}.delivery AS d
    WHERE d.delivery_id = target_delivery_id
    FOR UPDATE;

    IF current_status IS DISTINCT FROM 'validated'
        OR current_report ->> 'result' IS DISTINCT FROM 'passed' THEN
        RAISE EXCEPTION 'Delivery must have validated status and passed report';
    END IF;

    INSERT INTO {schema}.publication AS accepted (
        reporting_month, delivery_id, observation_sequence
    )
    SELECT d.reporting_month, d.delivery_id, d.observation_sequence
    FROM {schema}.delivery AS d
    WHERE d.delivery_id = target_delivery_id
    ON CONFLICT (reporting_month) DO UPDATE
        SET
            delivery_id = excluded.delivery_id,
            observation_sequence = excluded.observation_sequence
        WHERE excluded.observation_sequence > accepted.observation_sequence
    RETURNING TRUE INTO publication_changed;

    RETURN QUERY
    UPDATE {schema}.delivery AS d
    SET status = CASE
        WHEN COALESCE(publication_changed, FALSE) THEN 'published'
        ELSE 'stale'
    END
    WHERE d.delivery_id = target_delivery_id AND d.status = 'validated'
    RETURNING d.*;
END $$;
