INSERT INTO {schema}.publication (reporting_month, delivery_id)
VALUES ({reporting_month}, NULL)
ON CONFLICT (reporting_month) DO NOTHING;
