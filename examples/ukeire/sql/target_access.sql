REVOKE ALL ON DATABASE {target_database} FROM public;
-- Publisher supplies staged source rows and digests. Validator supplies decision report.
-- Both roles must act before publication. Store administrator can override role boundaries.
GRANT CONNECT ON DATABASE {target_database} TO {target_publisher};
GRANT USAGE ON SCHEMA {schema} TO {target_publisher};
GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {target_publisher};
GRANT INSERT ON {schema}.staged_order, {schema}.staged_lineitem
TO {target_publisher};

GRANT CONNECT, TEMPORARY ON DATABASE {target_database} TO {target_reader};
GRANT USAGE ON SCHEMA {schema} TO {target_reader};
GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {target_reader};
GRANT CONNECT ON DATABASE {target_database} TO {target_validator};
GRANT USAGE ON SCHEMA {schema} TO {target_validator};
GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {target_validator};

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA {schema} FROM public;
GRANT EXECUTE ON FUNCTION {schema}.register_delivery(UUID, DATE, TEXT, TEXT)
TO {target_publisher};
GRANT EXECUTE ON FUNCTION {schema}.bind_request(UUID, TEXT, DATE, UUID)
TO {target_publisher};
GRANT EXECUTE ON FUNCTION {schema}.publish_delivery(UUID)
TO {target_publisher};
GRANT EXECUTE ON FUNCTION {schema}.record_decision(UUID, TEXT, JSONB, JSONB)
TO {target_validator};

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA tpch FROM public;
GRANT USAGE ON SCHEMA tpch TO {target_reader}, {target_validator};
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA tpch TO {target_reader}, {target_validator};
