-- M10: manually issued fixed-amount coupons for a single store membership.
ALTER TABLE issued_coupons DROP CONSTRAINT issued_coupons_kind_check;
ALTER TABLE issued_coupons DROP CONSTRAINT issued_coupons_store_id_membership_id_kind_key;
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_kind_check
    CHECK (kind IN ('welcome_1000', 'manual_fixed'));

ALTER TABLE issued_coupons ADD COLUMN name varchar(120);
ALTER TABLE issued_coupons ADD COLUMN discount_amount integer;
ALTER TABLE issued_coupons ADD COLUMN minimum_payment_amount integer;
ALTER TABLE issued_coupons ADD COLUMN issued_by_account_id uuid REFERENCES accounts(id);
ALTER TABLE issued_coupons ADD COLUMN request_key uuid;
UPDATE issued_coupons SET name='가입 축하 쿠폰', discount_amount=1000,
    minimum_payment_amount=10000 WHERE kind='welcome_1000';
ALTER TABLE issued_coupons ALTER COLUMN name SET NOT NULL;
ALTER TABLE issued_coupons ALTER COLUMN discount_amount SET NOT NULL;
ALTER TABLE issued_coupons ALTER COLUMN minimum_payment_amount SET NOT NULL;
ALTER TABLE issued_coupons ADD CONSTRAINT issued_coupons_terms_check CHECK (
    length(btrim(name)) > 0 AND discount_amount > 0
    AND minimum_payment_amount >= discount_amount
    AND ((kind='welcome_1000' AND issued_by_account_id IS NULL AND request_key IS NULL)
      OR (kind='manual_fixed' AND issued_by_account_id IS NOT NULL AND request_key IS NOT NULL))
);
CREATE UNIQUE INDEX issued_coupons_welcome_once_idx ON issued_coupons(store_id,membership_id)
    WHERE kind='welcome_1000';
CREATE UNIQUE INDEX issued_coupons_request_once_idx ON issued_coupons(store_id,issued_by_account_id,request_key)
    WHERE request_key IS NOT NULL;

ALTER TABLE payment_benefits DROP CONSTRAINT payment_benefits_coupon_discount_check;
ALTER TABLE payment_benefits ADD CONSTRAINT payment_benefits_coupon_discount_check
    CHECK (coupon_discount >= 0);
