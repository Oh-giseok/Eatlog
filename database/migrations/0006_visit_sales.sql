-- C08 / M06-M09 / M17: order and payment records of an actual visit or POS entry.
-- A historical order may have no visit; an anonymous visit needs no account/customer.
CREATE TABLE sales_orders (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    visit_id uuid,
    origin varchar(120) NOT NULL,
    source_key varchar(120),
    ordered_at timestamptz NOT NULL,
    status varchar(120) NOT NULL,
    currency varchar(120) NOT NULL,
    gross_amount numeric(12,2) NOT NULL CHECK (gross_amount >= 0),
    discount_amount numeric(12,2) NOT NULL CHECK (discount_amount >= 0),
    net_amount numeric(12,2) NOT NULL CHECK (net_amount >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (discount_amount <= gross_amount),
    CHECK (net_amount = gross_amount - discount_amount),
    FOREIGN KEY (visit_id, store_id) REFERENCES visits(id, store_id),
    UNIQUE (id, store_id),
    UNIQUE (id, store_id, visit_id)
);
CREATE UNIQUE INDEX sales_orders_source_key_uq ON sales_orders(store_id, origin, source_key)
    WHERE source_key IS NOT NULL;
CREATE INDEX sales_orders_visit_idx ON sales_orders(visit_id) WHERE visit_id IS NOT NULL;

CREATE TABLE sales_order_items (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    visit_id uuid,
    order_id uuid NOT NULL,
    menu_item_id uuid,
    name_snapshot varchar(120) NOT NULL,
    quantity numeric(10,3) NOT NULL CHECK (quantity > 0),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price >= 0),
    discount_amount numeric(12,2) NOT NULL CHECK (discount_amount >= 0),
    line_amount numeric(12,2) NOT NULL CHECK (line_amount >= 0),
    status varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (order_id, store_id) REFERENCES sales_orders(id, store_id),
    FOREIGN KEY (order_id, store_id, visit_id) REFERENCES sales_orders(id, store_id, visit_id),
    FOREIGN KEY (menu_item_id, store_id) REFERENCES menu_items(id, store_id),
    UNIQUE (id, store_id, visit_id)
);

CREATE TABLE item_customer_attributions (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    visit_id uuid NOT NULL,
    order_item_id uuid NOT NULL,
    visit_customer_id uuid NOT NULL,
    attributed_quantity numeric(10,3) CHECK (attributed_quantity > 0),
    attribution_kind varchar(120) NOT NULL,
    confirmed_by_account_id uuid REFERENCES accounts(id),
    confirmed_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (order_item_id, store_id, visit_id) REFERENCES sales_order_items(id, store_id, visit_id),
    FOREIGN KEY (visit_customer_id, visit_id, store_id) REFERENCES visit_customers(id, visit_id, store_id),
    UNIQUE (order_item_id, visit_customer_id)
);

CREATE TABLE payments (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    order_id uuid NOT NULL,
    source_key varchar(120),
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    currency varchar(120) NOT NULL,
    method_code varchar(120) NOT NULL,
    status varchar(120) NOT NULL,
    paid_at timestamptz NOT NULL,
    provider_reference varchar(120),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (order_id, store_id) REFERENCES sales_orders(id, store_id),
    UNIQUE (id, store_id)
);
CREATE UNIQUE INDEX payments_source_key_uq ON payments(store_id, source_key) WHERE source_key IS NOT NULL;

CREATE TABLE payment_adjustments (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    payment_id uuid NOT NULL,
    source_key varchar(120),
    kind varchar(120) NOT NULL,
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    reason text,
    occurred_at timestamptz NOT NULL,
    recorded_by_account_id uuid REFERENCES accounts(id),
    provider_reference varchar(120),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (payment_id, store_id) REFERENCES payments(id, store_id)
);
CREATE UNIQUE INDEX payment_adjustments_source_key_uq ON payment_adjustments(store_id, source_key)
    WHERE source_key IS NOT NULL;

CREATE TABLE service_requests (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    store_customer_id uuid,
    reservation_id uuid,
    waitlist_entry_id uuid,
    visit_id uuid,
    submitted_by_account_id uuid REFERENCES accounts(id),
    body text NOT NULL,
    status varchar(120) NOT NULL,
    fulfilled_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(reservation_id, waitlist_entry_id, visit_id) = 1),
    FOREIGN KEY (store_customer_id, store_id) REFERENCES store_customers(id, store_id),
    FOREIGN KEY (reservation_id, store_id) REFERENCES reservations(id, store_id),
    FOREIGN KEY (waitlist_entry_id, store_id) REFERENCES waitlist_entries(id, store_id),
    FOREIGN KEY (visit_id, store_id) REFERENCES visits(id, store_id)
);

CREATE TABLE customer_notes (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    store_customer_id uuid NOT NULL,
    visit_id uuid,
    author_account_id uuid NOT NULL REFERENCES accounts(id),
    body text NOT NULL,
    updated_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (store_customer_id, store_id) REFERENCES store_customers(id, store_id),
    FOREIGN KEY (visit_id, store_id) REFERENCES visits(id, store_id)
);
