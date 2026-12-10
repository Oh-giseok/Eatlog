CREATE TABLE pos_item_refund_requests (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    order_item_id uuid NOT NULL,
    source_key varchar(120) NOT NULL,
    request_fingerprint jsonb NOT NULL,
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (order_item_id,order_id,store_id) REFERENCES sales_order_items(id,order_id,store_id),
    UNIQUE (store_id,source_key)
);
