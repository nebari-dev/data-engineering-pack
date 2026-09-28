CREATE FUNCTION {schema}.record_decision(
    target_delivery_id UUID, next_status TEXT, test_report JSONB, failure_evidence JSONB
) RETURNS SETOF {schema}.delivery -- noqa: CP05
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    UPDATE {schema}.delivery
    SET status = next_status, report = test_report, evidence = failure_evidence
    WHERE delivery_id = target_delivery_id
        AND status = 'pending'
        AND next_status IN ('pending', 'validated', 'held')
        AND test_report IS NOT NULL
    RETURNING *;
$$;
