-- C08 / M04 / M06-M09 / M17: confirmed participants and payment attribution.
-- A reservation creates a visit only on admission. The API inserts the booked
-- customer into visit_customers in that same transaction; the existing composite
-- FKs guarantee that the customer and visit belong to the same store.
-- Each visit can have one primary customer and any number of confirmed companions.
CREATE UNIQUE INDEX visit_customers_one_primary_per_visit_uq
    ON visit_customers(visit_id) WHERE party_role = 'primary';

-- One payment may be attributed to one confirmed participant. Multiple payments
-- may point to the same participant. No row means the payment is unattributed;
-- anonymous visits do not require a fabricated store customer or account.
-- Include the order identity in the payment FK so the order and participant
-- must both belong to the very same visit, not merely to the same store.
ALTER TABLE payments
    ADD CONSTRAINT payments_id_order_store_uq UNIQUE (id, order_id, store_id);

CREATE TABLE payment_customer_attributions (
    payment_id uuid PRIMARY KEY,
    order_id uuid NOT NULL,
    store_id uuid NOT NULL,
    visit_id uuid NOT NULL,
    visit_customer_id uuid NOT NULL,
    confirmed_by_account_id uuid NOT NULL REFERENCES accounts(id),
    confirmed_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (payment_id, order_id, store_id)
        REFERENCES payments(id, order_id, store_id),
    FOREIGN KEY (order_id, store_id, visit_id)
        REFERENCES sales_orders(id, store_id, visit_id),
    FOREIGN KEY (visit_customer_id, visit_id, store_id)
        REFERENCES visit_customers(id, visit_id, store_id)
);
CREATE INDEX payment_customer_attributions_customer_idx
    ON payment_customer_attributions(visit_customer_id, confirmed_at DESC);
