-- C09-C10 / M07-M10: store-scoped membership and benefit accounting.
-- Existing anonymous and app-linked store_customers remain valid without a phone.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE store_memberships (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    store_customer_id uuid NOT NULL,
    phone_lookup_hash char(64) NOT NULL,
    status varchar(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
    joined_at timestamptz NOT NULL DEFAULT now(),
    registered_by_account_id uuid NOT NULL REFERENCES accounts(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (store_customer_id, store_id) REFERENCES store_customers(id,store_id),
    UNIQUE (id,store_id),
    UNIQUE (store_id,store_customer_id),
    UNIQUE (store_id,phone_lookup_hash)
);

CREATE TABLE membership_events (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    actor_account_id uuid REFERENCES accounts(id),
    event_type varchar(40) NOT NULL,
    details jsonb NOT NULL DEFAULT '{}'::jsonb,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (membership_id,store_id) REFERENCES store_memberships(id,store_id)
);
CREATE INDEX membership_events_member_idx ON membership_events(membership_id,occurred_at);

CREATE TABLE issued_coupons (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    kind varchar(40) NOT NULL CHECK (kind='welcome_1000'),
    status varchar(20) NOT NULL CHECK (status IN ('available','used')),
    issued_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    used_payment_id uuid,
    FOREIGN KEY (membership_id,store_id) REFERENCES store_memberships(id,store_id),
    FOREIGN KEY (used_payment_id,store_id) REFERENCES payments(id,store_id),
    UNIQUE (id,store_id),
    UNIQUE (id,store_id,membership_id),
    UNIQUE (store_id,membership_id,kind),
    CHECK (expires_at > issued_at),
    CHECK ((status='used') = (used_payment_id IS NOT NULL))
);

CREATE TABLE payment_benefits (
    payment_id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    coupon_id uuid,
    coupon_discount integer NOT NULL DEFAULT 0 CHECK (coupon_discount IN (0,1000)),
    points_spent integer NOT NULL DEFAULT 0 CHECK (points_spent >= 0),
    points_earned integer NOT NULL DEFAULT 0 CHECK (points_earned >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (payment_id,store_id) REFERENCES payments(id,store_id),
    FOREIGN KEY (membership_id,store_id) REFERENCES store_memberships(id,store_id),
    FOREIGN KEY (coupon_id,store_id,membership_id)
        REFERENCES issued_coupons(id,store_id,membership_id),
    CHECK ((coupon_id IS NULL) = (coupon_discount=0)),
    CHECK (coupon_discount=0 OR points_spent=0)
);

ALTER TABLE payment_adjustments ADD CONSTRAINT payment_adjustments_id_store_uq UNIQUE (id,store_id);

CREATE TABLE points_ledger (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    payment_id uuid,
    adjustment_id uuid,
    event_type varchar(30) NOT NULL CHECK (event_type IN ('earned','spent','earn_reversed','spend_restored')),
    points_delta integer NOT NULL CHECK (points_delta <> 0),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (membership_id,store_id) REFERENCES store_memberships(id,store_id),
    FOREIGN KEY (payment_id,store_id) REFERENCES payments(id,store_id),
    FOREIGN KEY (adjustment_id,store_id) REFERENCES payment_adjustments(id,store_id),
    CHECK (num_nonnulls(payment_id,adjustment_id)=1),
    CHECK ((event_type IN ('earned','spend_restored') AND points_delta>0)
        OR (event_type IN ('spent','earn_reversed') AND points_delta<0)),
    UNIQUE (store_id,payment_id,event_type),
    UNIQUE (store_id,adjustment_id,event_type)
);
CREATE INDEX points_ledger_member_idx ON points_ledger(membership_id,occurred_at);
