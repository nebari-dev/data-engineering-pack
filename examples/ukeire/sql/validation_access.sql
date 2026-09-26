GRANT CONNECT, TEMPORARY ON DATABASE {target_database} TO {target_reader};
GRANT USAGE ON SCHEMA {schema} TO {target_reader};
GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {target_reader};
GRANT CONNECT ON DATABASE {target_database} TO {target_validator};
GRANT USAGE ON SCHEMA {schema} TO {target_validator};
GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {target_validator};

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA tpch FROM public;
GRANT USAGE ON SCHEMA tpch TO {target_reader}, {target_validator};
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA tpch TO {target_reader}, {target_validator};
