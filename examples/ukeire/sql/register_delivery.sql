INSERT INTO {schema}.delivery (
    delivery_id, reporting_month, candidate_revision, snapshot_name,
    source_snapshot_at, input_digest, contract_digest
)
VALUES (
    {delivery_id}, {reporting_month}, {candidate_revision}, {snapshot_name},
    {source_snapshot_at}, {input_digest}, {contract_digest}
)
RETURNING *;
