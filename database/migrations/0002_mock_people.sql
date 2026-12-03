-- Development-only registry of synthetic people. Codes are stored as hashes.
-- A person_id is assigned by the seed, never by a signup request.
CREATE TABLE auth_mock_people (
    id uuid PRIMARY KEY,
    label text NOT NULL UNIQUE,
    proof_hash char(64) NOT NULL UNIQUE,
    status text NOT NULL CHECK (status IN ('active', 'inactive')),
    created_at timestamptz NOT NULL DEFAULT now()
);
