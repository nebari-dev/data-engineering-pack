CREATE TABLE {schema}.delivery (
    delivery_id UUID PRIMARY KEY,
    reporting_month DATE NOT NULL CHECK (EXTRACT(DAY FROM reporting_month) = 1),
    observation_sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT CLOCK_TIMESTAMP(),
    input_digest TEXT NOT NULL,
    execution_digest TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'validated', 'held', 'published', 'stale')),
    report JSONB,
    evidence JSONB,
    CHECK (status = 'pending' OR report IS NOT NULL)
);

CREATE TABLE {schema}.delivery_request (
    airflow_instance_id UUID NOT NULL,
    request_key TEXT NOT NULL CHECK (OCTET_LENGTH(request_key) BETWEEN 1 AND 1024),
    reporting_month DATE NOT NULL CHECK (EXTRACT(DAY FROM reporting_month) = 1),
    delivery_id UUID NOT NULL REFERENCES {schema}.delivery (delivery_id),
    PRIMARY KEY (airflow_instance_id, request_key, reporting_month)
);

CREATE TABLE {schema}.publication (
    reporting_month DATE PRIMARY KEY,
    delivery_id UUID NOT NULL REFERENCES {schema}.delivery (delivery_id),
    observation_sequence BIGINT NOT NULL
);

CREATE VIEW {schema}.accepted_order AS
SELECT o.*
FROM {schema}.staged_order AS o
INNER JOIN {schema}.publication AS p ON o.delivery_id = p.delivery_id;

CREATE VIEW {schema}.accepted_lineitem AS
SELECT l.*
FROM {schema}.staged_lineitem AS l
INNER JOIN {schema}.publication AS p ON l.delivery_id = p.delivery_id;

CREATE FUNCTION {schema}.seal_delivery() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' AND EXISTS (
        SELECT 1 FROM {schema}.delivery WHERE delivery_id = OLD.delivery_id
    ) THEN
        RAISE EXCEPTION 'Registered delivery cannot change';
    END IF;
    IF TG_OP <> 'DELETE' AND EXISTS (
        SELECT 1 FROM {schema}.delivery WHERE delivery_id = NEW.delivery_id
    ) THEN
        RAISE EXCEPTION 'Registered delivery cannot change';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER sealed_order BEFORE INSERT OR UPDATE OR DELETE
ON {schema}.staged_order FOR EACH ROW EXECUTE FUNCTION {schema}.seal_delivery();
CREATE TRIGGER sealed_lineitem BEFORE INSERT OR UPDATE OR DELETE
ON {schema}.staged_lineitem FOR EACH ROW EXECUTE FUNCTION {schema}.seal_delivery();

ALTER TABLE {schema}.staged_order
ADD CONSTRAINT staged_order_delivery_fkey
FOREIGN KEY (delivery_id) REFERENCES {schema}.delivery (delivery_id)
DEFERRABLE INITIALLY DEFERRED;
