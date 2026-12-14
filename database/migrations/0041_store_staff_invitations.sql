-- A02/M01: one-time, store-scoped staff invitation links. Raw tokens never enter the DB.
CREATE TABLE store_staff_invitations (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    created_by_account_id uuid NOT NULL REFERENCES accounts(id),
    token_hash char(64) NOT NULL UNIQUE,
    role_code varchar(120) NOT NULL CHECK (role_code IN ('hall', 'kitchen', 'manager', 'finance')),
    permissions jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(permissions) = 'object'),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked')),
    expires_at timestamptz NOT NULL,
    accepted_by_account_id uuid REFERENCES accounts(id),
    accepted_at timestamptz,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'accepted') = (accepted_at IS NOT NULL AND accepted_by_account_id IS NOT NULL)),
    CHECK ((status = 'revoked') = (revoked_at IS NOT NULL))
);
CREATE INDEX store_staff_invitations_store_idx ON store_staff_invitations(store_id, created_at DESC);
