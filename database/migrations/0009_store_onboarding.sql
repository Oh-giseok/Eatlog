-- A02/M01: existing catalog stores keep their current visibility; new stores start private.
ALTER TABLE stores ADD COLUMN is_published boolean NOT NULL DEFAULT true;

CREATE TABLE store_registration_requests (
    account_id uuid NOT NULL REFERENCES accounts(id),
    request_key varchar(120) NOT NULL,
    request_hash char(64) NOT NULL,
    store_id uuid NOT NULL UNIQUE REFERENCES stores(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, request_key)
);
