INSERT INTO {schema}.staged_lineitem (
    delivery_id, order_key, line_number, extended_price, discount, tax
)
VALUES (
    {delivery_id}, {order_key}, {line_number}, {extended_price}, {discount}, {tax}
);
