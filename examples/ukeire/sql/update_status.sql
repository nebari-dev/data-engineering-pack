UPDATE {schema}.delivery
SET status = {status}
WHERE delivery_id = {delivery_id} AND status = 'validated'
RETURNING *;
