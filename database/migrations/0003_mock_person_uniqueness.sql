-- The synthetic person ID is the source of truth for mock uniqueness.
-- HMAC digests may change when local secrets rotate; this FK stays stable.
ALTER TABLE auth_verification_tickets
    ADD COLUMN mock_person_id uuid REFERENCES auth_mock_people(id);

ALTER TABLE account_person_keys
    ADD COLUMN mock_person_id uuid UNIQUE REFERENCES auth_mock_people(id);
