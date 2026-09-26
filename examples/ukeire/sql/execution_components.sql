SELECT
    'function' AS component,
    p.oid::regprocedure::text AS component_name,
    pg_get_functiondef(p.oid) AS definition
FROM pg_proc AS p
INNER JOIN pg_namespace AS n ON p.pronamespace = n.oid
WHERE n.nspname IN ('tpch', {target_schema})

UNION ALL

SELECT
    'column' AS component,
    c.relname || '.' || a.attname AS component_name,
    format_type(a.atttypid, a.atttypmod) AS definition
FROM pg_attribute AS a
INNER JOIN pg_class AS c ON a.attrelid = c.oid
INNER JOIN pg_namespace AS n ON c.relnamespace = n.oid
WHERE
    n.nspname = {target_schema}
    AND c.relname IN ('staged_order', 'staged_lineitem')
    AND a.attnum > 0
    AND NOT a.attisdropped
ORDER BY component, component_name;
