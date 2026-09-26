SELECT
    current_schema() AS schema_name,
    to_regclass('delivery') IS NOT NULL
    AND to_regclass('publication') IS NOT NULL
    AND to_regclass('delivery_request') IS NOT NULL
    AND to_regclass('staged_order') IS NOT NULL
    AND to_regclass('staged_lineitem') IS NOT NULL
    AND to_regclass('accepted_order') IS NOT NULL
    AND to_regclass('accepted_lineitem') IS NOT NULL
    AND EXISTS (
        SELECT 1
        FROM pg_constraint AS constraint_entry
        WHERE
            constraint_entry.conname = 'staged_order_delivery_fkey'
            AND constraint_entry.conrelid = to_regclass('staged_order')
            AND constraint_entry.confrelid = to_regclass('delivery')
            AND constraint_entry.contype = 'f'
            AND constraint_entry.condeferrable
            AND constraint_entry.condeferred
    )
    AND EXISTS (
        SELECT 1
        FROM pg_namespace AS n
        INNER JOIN pg_roles AS owner_role ON n.nspowner = owner_role.oid
        INNER JOIN pg_database AS db ON db.datname = current_database()
        WHERE
            n.nspname = current_schema()
            AND n.nspowner = db.datdba
            AND NOT owner_role.rolcanlogin
    )
    AND (
        SELECT count(*)
        FROM information_schema.columns
        WHERE
            table_schema = current_schema()
            AND (table_name, column_name) IN (
                ('delivery', 'observation_sequence'),
                ('delivery', 'registered_at'),
                ('delivery', 'execution_digest'),
                ('delivery_request', 'airflow_instance_id'),
                ('delivery_request', 'request_key'),
                ('delivery_request', 'delivery_id'),
                ('publication', 'observation_sequence')
            )
    ) = 7
    AND to_regprocedure('record_decision(uuid,text,jsonb,jsonb)') IS NOT NULL
    AND to_regprocedure('register_delivery(uuid,date,text,text)') IS NOT NULL
    AND to_regprocedure('bind_request(uuid,text,date,uuid)') IS NOT NULL
    AND to_regprocedure('publish_delivery(uuid)') IS NOT NULL AS initialized,
    (
        SELECT owner_role.rolname
        FROM pg_namespace AS n
        INNER JOIN pg_roles AS owner_role ON n.nspowner = owner_role.oid
        WHERE n.nspname = current_schema()
    ) AS owner_role;
