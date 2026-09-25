GRANT CONNECT ON DATABASE {source_database} TO {source_user};
GRANT USAGE ON SCHEMA tpch_raw, tpch_corrected_source TO {source_user};
GRANT SELECT ON ALL TABLES IN SCHEMA tpch_raw, tpch_corrected_source TO {source_user};
