REVOKE ALL ON DATABASE {source_database} FROM public;
GRANT CONNECT ON DATABASE {source_database} TO {source_user};
GRANT USAGE ON SCHEMA {source_schema} TO {source_user};
GRANT SELECT ON {source_schema}.orders, {source_schema}.lineitem TO {source_user};
