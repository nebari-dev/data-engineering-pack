INSERT INTO {schema}.delivery (
    delivery_id, reporting_month, candidate_revision, snapshot_name,
    expected_predecessor_id, input_digest, contract_digest
)
VALUES (
    {delivery_id}, {reporting_month}, {candidate_revision}, {snapshot_name},
    {expected_predecessor_id}, {input_digest}, {contract_digest}
)
RETURNING *;
