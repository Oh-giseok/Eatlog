-- M10: one store-membership campaign owns its terms and issued coupons.
ALTER TABLE store_campaigns DROP CONSTRAINT store_campaigns_status_check;
ALTER TABLE store_campaigns ADD CONSTRAINT store_campaigns_status_check
    CHECK (status IN ('draft','active'));
ALTER TABLE store_campaigns ADD COLUMN coupon_name varchar(120);
ALTER TABLE store_campaigns ADD COLUMN discount_amount integer;
ALTER TABLE store_campaigns ADD COLUMN minimum_payment_amount integer;
ALTER TABLE store_campaigns ADD COLUMN creation_members uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE store_campaigns ADD CONSTRAINT store_campaigns_coupon_terms_check CHECK (
    (coupon_name IS NULL AND discount_amount IS NULL AND minimum_payment_amount IS NULL)
    OR (coupon_name IS NOT NULL AND length(btrim(coupon_name)) > 0
        AND discount_amount > 0 AND minimum_payment_amount >= discount_amount)
);
ALTER TABLE store_campaigns ADD CONSTRAINT store_campaigns_active_terms_check
    CHECK (status <> 'active' OR coupon_name IS NOT NULL);

ALTER TABLE issued_coupons ADD COLUMN campaign_id uuid;
ALTER TABLE issued_coupons ADD COLUMN valid_from timestamptz;
UPDATE issued_coupons SET valid_from=issued_at;
ALTER TABLE issued_coupons ALTER COLUMN valid_from SET NOT NULL;
ALTER TABLE issued_coupons ALTER COLUMN valid_from SET DEFAULT now();
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_valid_period_check
    CHECK (valid_from < expires_at);
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_campaign_fk
    FOREIGN KEY (campaign_id,store_id) REFERENCES store_campaigns(id,store_id);
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_campaign_kind_check
    CHECK (campaign_id IS NULL OR kind='manual_fixed');
CREATE UNIQUE INDEX issued_coupons_campaign_member_once_idx
    ON issued_coupons(campaign_id,membership_id) WHERE campaign_id IS NOT NULL;
