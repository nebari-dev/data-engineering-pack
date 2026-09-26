CREATE SCHEMA IF NOT EXISTS tpch;

CREATE OR REPLACE FUNCTION tpch.line_item_total_amount(
    extended_price NUMERIC,
    discount NUMERIC,
    tax NUMERIC
) RETURNS NUMERIC
LANGUAGE sql
IMMUTABLE
STRICT
AS $$
    -- TPC H 3.3.2.1 truncates discounted amount and taxed amount per line.
    SELECT TRUNC(
        TRUNC(extended_price * (1 - discount), 2) * (1 + tax),
        2
    )
$$;
