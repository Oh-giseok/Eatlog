ALTER TABLE sales_orders ADD COLUMN revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0);
CREATE FUNCTION increment_sales_order_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.revision := OLD.revision + 1;
    RETURN NEW;
END;
$$;
CREATE TRIGGER sales_order_revision BEFORE UPDATE OF status,gross_amount,net_amount ON sales_orders
    FOR EACH ROW EXECUTE FUNCTION increment_sales_order_revision();
ALTER TABLE sales_order_items ADD UNIQUE (id,order_id,store_id);

CREATE TABLE pos_checkouts (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    visit_id uuid NOT NULL,
    source_key varchar(120) NOT NULL,
    request_fingerprint jsonb NOT NULL,
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (visit_id,store_id) REFERENCES visits(id,store_id),
    UNIQUE (store_id,source_key)
);

CREATE TABLE payment_item_allocations (
    payment_id uuid NOT NULL,
    order_item_id uuid NOT NULL,
    order_id uuid NOT NULL,
    store_id uuid NOT NULL,
    cash_amount numeric(12,2) NOT NULL CHECK (cash_amount >= 0),
    discount_amount numeric(12,2) NOT NULL CHECK (discount_amount >= 0),
    CHECK (cash_amount + discount_amount > 0),
    PRIMARY KEY (payment_id,order_item_id),
    UNIQUE (payment_id,order_item_id,store_id),
    FOREIGN KEY (payment_id,order_id,store_id) REFERENCES payments(id,order_id,store_id),
    FOREIGN KEY (order_item_id,order_id,store_id) REFERENCES sales_order_items(id,order_id,store_id)
);
CREATE INDEX payment_item_allocations_item_idx ON payment_item_allocations(order_item_id);

ALTER TABLE payment_adjustments ADD UNIQUE (id,payment_id,store_id);

CREATE TABLE payment_item_refunds (
    adjustment_id uuid NOT NULL,
    payment_id uuid NOT NULL,
    order_item_id uuid NOT NULL,
    store_id uuid NOT NULL,
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    PRIMARY KEY (adjustment_id,order_item_id),
    FOREIGN KEY (adjustment_id,payment_id,store_id) REFERENCES payment_adjustments(id,payment_id,store_id),
    FOREIGN KEY (payment_id,order_item_id,store_id) REFERENCES payment_item_allocations(payment_id,order_item_id,store_id)
);
CREATE INDEX payment_item_refunds_payment_item_idx ON payment_item_refunds(payment_id,order_item_id);
ALTER TABLE payment_adjustments ADD COLUMN requested_order_item_id uuid;
ALTER TABLE payment_adjustments ADD FOREIGN KEY (payment_id,requested_order_item_id)
    REFERENCES payment_item_allocations(payment_id,order_item_id);
