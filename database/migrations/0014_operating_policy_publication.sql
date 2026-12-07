-- M01/M04/M05: keep published operating policy intervals disjoint and retries idempotent.
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE operating_policies
    ADD COLUMN publish_request_key uuid,
    ADD COLUMN publish_request_digest char(64),
    ADD CONSTRAINT operating_policies_publish_request_pair_ck
        CHECK ((publish_request_key IS NULL) = (publish_request_digest IS NULL)),
    ADD CONSTRAINT operating_policies_no_effective_overlap
        EXCLUDE USING gist (
            store_id WITH =,
            tstzrange(effective_from, effective_to, '[)') WITH &&
        );

CREATE UNIQUE INDEX operating_policies_publish_request_uq
    ON operating_policies(store_id, publish_request_key)
    WHERE publish_request_key IS NOT NULL;
