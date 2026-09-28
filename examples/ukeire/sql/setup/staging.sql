CREATE SCHEMA {schema};

CREATE TABLE {schema}.staged_order (
    delivery_id UUID NOT NULL,
    order_key BIGINT NOT NULL,
    order_date DATE NOT NULL,
    declared_total NUMERIC(15, 2) NOT NULL CHECK (declared_total >= 0),
    PRIMARY KEY (delivery_id, order_key)
);

CREATE TABLE {schema}.staged_lineitem (
    delivery_id UUID NOT NULL,
    order_key BIGINT NOT NULL,
    line_number INTEGER NOT NULL CHECK (line_number > 0),
    extended_price NUMERIC(15, 2) NOT NULL CHECK (extended_price >= 0),
    discount NUMERIC(3, 2) NOT NULL CHECK (discount BETWEEN 0 AND 1),
    tax NUMERIC(3, 2) NOT NULL CHECK (tax BETWEEN 0 AND 1),
    PRIMARY KEY (delivery_id, order_key, line_number),
    FOREIGN KEY (delivery_id, order_key)
    REFERENCES {schema}.staged_order (delivery_id, order_key)
);
