UPDATE {schema}.publication
SET delivery_id = {delivery_id}
WHERE
    reporting_month = {reporting_month}
    AND
    delivery_id IS NOT DISTINCT FROM {predecessor}
    AND EXISTS (
        SELECT 1 FROM {schema}.delivery
        WHERE
            delivery_id = {delivery_id}
            AND reporting_month = {reporting_month}
            AND status = 'validated'
            AND report ->> 'result' = 'passed'
    )
RETURNING delivery_id;
