-- M10: store-authored campaign drafts. Customer publication and coupon issuance are separate policies.
CREATE TABLE store_campaigns (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    created_by_account_id uuid NOT NULL REFERENCES accounts(id),
    request_key uuid NOT NULL,
    title varchar(120) NOT NULL CHECK (btrim(title) <> ''),
    description text NOT NULL DEFAULT '' CHECK (char_length(description) <= 2000),
    audience varchar(30) NOT NULL DEFAULT 'store_membership' CHECK (audience = 'store_membership'),
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    status varchar(20) NOT NULL DEFAULT 'draft' CHECK (status = 'draft'),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (starts_at < ends_at),
    UNIQUE (id, store_id),
    UNIQUE (store_id, created_by_account_id, request_key)
);
CREATE INDEX store_campaigns_store_created_idx ON store_campaigns(store_id, created_at DESC, id);
