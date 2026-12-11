-- M10: reversible operational removal while keeping payment and coupon history.
ALTER TABLE issued_coupons DROP CONSTRAINT issued_coupons_status_check;
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_status_check
    CHECK (status IN ('available','used','revoked'));
ALTER TABLE issued_coupons ADD COLUMN revoked_at timestamptz;
ALTER TABLE issued_coupons ADD COLUMN revoked_by_account_id uuid REFERENCES accounts(id);
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_revocation_check
    CHECK ((status='revoked') = (revoked_at IS NOT NULL)
       AND (revoked_at IS NULL) = (revoked_by_account_id IS NULL));

ALTER TABLE store_campaigns DROP CONSTRAINT store_campaigns_status_check;
ALTER TABLE store_campaigns ADD CONSTRAINT store_campaigns_status_check
    CHECK (status IN ('draft','active','cancelled'));
ALTER TABLE store_campaigns ADD COLUMN cancelled_at timestamptz;
ALTER TABLE store_campaigns ADD COLUMN cancelled_by_account_id uuid REFERENCES accounts(id);
ALTER TABLE store_campaigns ADD CONSTRAINT store_campaigns_cancellation_check
    CHECK ((status='cancelled') = (cancelled_at IS NOT NULL)
       AND (cancelled_at IS NULL) = (cancelled_by_account_id IS NULL));
