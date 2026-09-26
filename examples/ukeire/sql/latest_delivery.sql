SELECT * FROM {schema}.delivery
WHERE reporting_month = {reporting_month}
ORDER BY observation_sequence DESC
LIMIT 1;
