-- M13/M16: categorise a merchant's own AI conversations in the CRM.
-- The conversation and category assignment expire together after 30 days.
ALTER TABLE ai_sessions
    ADD CONSTRAINT ai_sessions_store_owner_scope_key UNIQUE (id, account_id, store_id);

CREATE TABLE crm_ai_conversation_categories (
    session_id uuid PRIMARY KEY,
    account_id uuid NOT NULL,
    store_id uuid NOT NULL,
    category_code varchar(20) NOT NULL
        CHECK (category_code IN ('sales', 'visits', 'booking_waitlist')),
    assigned_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (session_id, account_id, store_id)
        REFERENCES ai_sessions(id, account_id, store_id) ON DELETE CASCADE
);
CREATE INDEX crm_ai_conversation_categories_owner_idx
    ON crm_ai_conversation_categories(account_id, store_id, category_code, assigned_at DESC);
