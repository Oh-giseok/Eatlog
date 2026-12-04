-- M06 / M17: preserve pre-payment virtual POS order edits and cancellations.
-- One idempotency key identifies one order change within a store. Snapshots
-- include the old item attribution links before they are removed on an edit.
CREATE TABLE sales_order_events (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    order_id uuid NOT NULL,
    actor_account_id uuid NOT NULL REFERENCES accounts(id),
    event_type text NOT NULL CHECK (event_type IN ('order_edited', 'order_cancelled')),
    source_key varchar(120) NOT NULL,
    request_fingerprint jsonb NOT NULL,
    before_snapshot jsonb NOT NULL,
    after_snapshot jsonb NOT NULL,
    occurred_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (order_id, store_id) REFERENCES sales_orders(id, store_id),
    UNIQUE (store_id, source_key)
);
CREATE INDEX sales_order_events_order_time_idx
    ON sales_order_events(store_id, order_id, occurred_at, id);
