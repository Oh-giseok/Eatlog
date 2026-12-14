-- C11/M10: account-owned store interests and separate promotional consent.
CREATE TABLE customer_store_interests (
    account_id uuid NOT NULL REFERENCES accounts(id),
    store_id uuid NOT NULL REFERENCES stores(id),
    interested_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (account_id, store_id)
);
CREATE INDEX customer_store_interests_store_idx ON customer_store_interests(store_id, account_id);

CREATE TABLE customer_store_promotion_consents (
    account_id uuid NOT NULL,
    store_id uuid NOT NULL,
    consented_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    withdrawn_at timestamptz,
    PRIMARY KEY (account_id, store_id),
    FOREIGN KEY (account_id, store_id)
        REFERENCES customer_store_interests(account_id, store_id) ON DELETE CASCADE
);
CREATE INDEX customer_store_promotion_consents_active_store_idx
    ON customer_store_promotion_consents(store_id, account_id)
    WHERE withdrawn_at IS NULL;

ALTER TABLE notifications DROP CONSTRAINT notifications_source_type_check;
ALTER TABLE notifications ADD CONSTRAINT notifications_source_type_check
    CHECK (source_type IN ('reservation', 'waitlist', 'complaint', 'review', 'campaign'));
CREATE UNIQUE INDEX notifications_campaign_account_source_uq
    ON notifications(account_id, source_id)
    WHERE source_type = 'campaign' AND event_type = 'campaign_published';
