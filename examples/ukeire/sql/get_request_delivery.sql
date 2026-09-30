SELECT d.*
FROM {schema}.delivery_request AS r
INNER JOIN {schema}.delivery AS d ON r.delivery_id = d.delivery_id
WHERE
    r.airflow_instance_id = {airflow_instance_id}
    AND r.request_key = {request_key}
    AND r.reporting_month = {reporting_month};
