ALTER TABLE stores
    ADD COLUMN membership_earn_rate_bps integer NOT NULL DEFAULT 100
    CHECK (membership_earn_rate_bps BETWEEN 0 AND 3000);

-- Older payment rows retain the actual earned amount in points_earned.
ALTER TABLE payment_benefits
    DROP CONSTRAINT payment_benefits_check1,
    ADD COLUMN earn_rate_bps integer CHECK (earn_rate_bps BETWEEN 0 AND 3000);
