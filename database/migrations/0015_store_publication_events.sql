-- M01/C02: record the first owner-approved customer publication.
CREATE TABLE store_publication_events (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    actor_account_id uuid NOT NULL REFERENCES accounts(id),
    previous_is_published boolean NOT NULL DEFAULT false CHECK (previous_is_published = false),
    new_is_published boolean NOT NULL DEFAULT true CHECK (new_is_published = true),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (store_id)
);
