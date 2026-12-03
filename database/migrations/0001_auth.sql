-- A01-A02 physical slice of the logical ERD. Apply with scripts/migrate_auth.py.
CREATE TABLE accounts (
    id uuid PRIMARY KEY,
    status text NOT NULL CHECK (status IN ('active', 'disabled')),
    preferred_mode text NOT NULL CHECK (preferred_mode IN ('customer', 'store')),
    display_name varchar(120) NOT NULL,
    last_login_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth_identities (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    provider text NOT NULL CHECK (provider IN ('local', 'google', 'naver', 'kakao')),
    provider_subject varchar(320) NOT NULL,
    credential_hash text,
    verified_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (provider, provider_subject),
    CHECK ((provider = 'local' AND credential_hash IS NOT NULL) OR (provider <> 'local' AND credential_hash IS NULL))
);

CREATE TABLE account_profiles (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL UNIQUE REFERENCES accounts(id),
    contact_phone_cipher text,
    contact_phone_hash varchar(120),
    phone_verified_at timestamptz,
    preferred_region varchar(120),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Protected, stable person key. The raw provider CI/DI and legal ID are not stored.
CREATE TABLE account_person_keys (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL UNIQUE REFERENCES accounts(id),
    key_scope text NOT NULL,
    key_digest char(64) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (key_scope, key_digest)
);

CREATE TABLE identity_verifications (
    id uuid PRIMARY KEY,
    account_id uuid REFERENCES accounts(id),
    purpose text NOT NULL,
    verifier text NOT NULL,
    status text NOT NULL,
    verified_at timestamptz,
    expires_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (status IN ('verified', 'expired'))
);

-- A short lived pre-account ticket; the ticket and person identifier are hashed.
CREATE TABLE auth_verification_tickets (
    ticket_hash char(64) PRIMARY KEY,
    key_scope text NOT NULL,
    key_digest char(64) NOT NULL,
    verifier text NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth_sessions (
    token_hash char(64) PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auth_sessions_account_idx ON auth_sessions(account_id);

CREATE TABLE stores (
    id uuid PRIMARY KEY,
    name varchar(120) NOT NULL,
    address text NOT NULL,
    timezone varchar(120) NOT NULL,
    status text NOT NULL CHECK (status IN ('active', 'inactive')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE store_staff (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    account_id uuid NOT NULL REFERENCES accounts(id),
    role_code varchar(120) NOT NULL,
    permissions jsonb NOT NULL DEFAULT '{}'::jsonb,
    status text NOT NULL CHECK (status IN ('active', 'inactive')),
    joined_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (store_id, account_id)
);

CREATE TABLE auth_oauth_flows (
    state_hash char(64) PRIMARY KEY,
    provider text NOT NULL CHECK (provider IN ('google', 'naver', 'kakao')),
    purpose text NOT NULL CHECK (purpose IN ('login', 'link')),
    account_id uuid REFERENCES accounts(id),
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth_pending_social (
    token_hash char(64) PRIMARY KEY,
    provider text NOT NULL CHECK (provider IN ('google', 'naver', 'kakao')),
    provider_subject varchar(320) NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
