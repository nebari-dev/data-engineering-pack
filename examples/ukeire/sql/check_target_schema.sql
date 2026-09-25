SELECT
    current_schema() AS schema_name,
    to_regclass('delivery') IS NOT NULL
    AND to_regclass('publication') IS NOT NULL
    AND to_regclass('staged_order') IS NOT NULL
    AND to_regclass('staged_lineitem') IS NOT NULL
    AND to_regclass('accepted_order') IS NOT NULL
    AND to_regclass('accepted_lineitem') IS NOT NULL
    AND EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE
            table_schema = current_schema()
            AND table_name = 'delivery'
            AND column_name = 'source_snapshot_at'
    )
    AND EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE
            table_schema = current_schema()
            AND table_name = 'publication'
            AND column_name = 'source_snapshot_at'
    )
    AND to_regprocedure('record_decision(uuid,text,jsonb,jsonb)') IS NOT NULL AS initialized;
