SELECT
    current_schema() AS schema_name,
    to_regclass('delivery') IS NOT NULL
    AND to_regclass('publication') IS NOT NULL
    AND to_regclass('staged_order') IS NOT NULL
    AND to_regclass('staged_lineitem') IS NOT NULL
    AND to_regclass('accepted_order') IS NOT NULL
    AND to_regclass('accepted_lineitem') IS NOT NULL
    AND to_regprocedure('record_decision(uuid,text,jsonb,jsonb)') IS NOT NULL AS initialized;
