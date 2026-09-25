INSERT INTO {schema}.publication AS accepted (
    reporting_month, delivery_id, source_snapshot_at
)
SELECT
    reporting_month,
    delivery_id,
    source_snapshot_at
FROM {schema}.delivery
WHERE
    delivery_id = {delivery_id}
    AND status = 'validated'
    AND report ->> 'result' = 'passed'
ON CONFLICT (reporting_month) DO UPDATE
    SET
        delivery_id = excluded.delivery_id,
        source_snapshot_at = excluded.source_snapshot_at
    WHERE excluded.source_snapshot_at > accepted.source_snapshot_at
RETURNING delivery_id;
