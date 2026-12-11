-- M10/C09: store members can see an event only after explicit app publication.
ALTER TABLE store_campaigns
    ADD COLUMN app_visible boolean NOT NULL DEFAULT false,
    ADD COLUMN app_published_at timestamptz,
    ADD COLUMN app_published_by_account_id uuid REFERENCES accounts(id);

ALTER TABLE store_campaigns ADD CONSTRAINT store_campaigns_app_visibility_check CHECK (
    (app_visible AND app_published_at IS NOT NULL AND app_published_by_account_id IS NOT NULL)
    OR (NOT app_visible AND app_published_at IS NULL AND app_published_by_account_id IS NULL)
);

CREATE INDEX store_campaigns_member_app_idx
    ON store_campaigns(store_id,ends_at,starts_at)
    WHERE app_visible AND status='active';
