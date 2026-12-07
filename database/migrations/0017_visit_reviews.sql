-- CX02: one review per confirmed app visit for the lifetime of that visit.
-- Receipt and at least one food/store photo are mandatory for active reviews.
CREATE TABLE reviews (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    store_id uuid NOT NULL REFERENCES stores(id),
    visit_id uuid NOT NULL,
    request_key uuid NOT NULL,
    rating integer NOT NULL CHECK (rating BETWEEN 1 AND 5),
    body text NOT NULL CHECK (length(btrim(body)) > 0),
    status varchar(20) NOT NULL DEFAULT 'published'
        CHECK (status IN ('published','deleted')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK ((status = 'deleted') = (deleted_at IS NOT NULL)),
    FOREIGN KEY (visit_id,store_id) REFERENCES visits(id,store_id),
    UNIQUE (visit_id),
    UNIQUE (account_id,request_key),
    UNIQUE (id,store_id)
);
CREATE INDEX reviews_store_created_idx ON reviews(store_id,created_at DESC)
    WHERE status='published';
CREATE INDEX reviews_account_created_idx ON reviews(account_id,created_at DESC);

CREATE FUNCTION check_review_visit_owner() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM visit_customers vc JOIN visits v
          ON (v.id,v.store_id)=(vc.visit_id,vc.store_id)
        WHERE vc.visit_id=NEW.visit_id AND vc.store_id=NEW.store_id
          AND vc.account_id_at_confirmation=NEW.account_id
          AND v.status IN ('arrived','completed')
    ) THEN
        RAISE EXCEPTION 'review requires a confirmed visit owner' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER reviews_visit_owner_guard BEFORE INSERT OR UPDATE OF account_id,store_id,visit_id
    ON reviews FOR EACH ROW EXECUTE FUNCTION check_review_visit_owner();

CREATE TABLE review_uploads (
    asset_id uuid PRIMARY KEY,
    store_id uuid NOT NULL,
    visit_id uuid NOT NULL,
    account_id uuid NOT NULL REFERENCES accounts(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (asset_id,store_id) REFERENCES media_assets(id,store_id),
    FOREIGN KEY (visit_id,store_id) REFERENCES visits(id,store_id)
);

CREATE TABLE review_media (
    id uuid PRIMARY KEY,
    review_id uuid NOT NULL,
    store_id uuid NOT NULL,
    asset_id uuid NOT NULL UNIQUE,
    kind varchar(20) NOT NULL CHECK (kind IN ('receipt','visit_photo')),
    position integer NOT NULL CHECK (position >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (review_id,store_id) REFERENCES reviews(id,store_id),
    FOREIGN KEY (asset_id,store_id) REFERENCES media_assets(id,store_id),
    UNIQUE (review_id,kind,position)
);
CREATE UNIQUE INDEX review_one_receipt_uq ON review_media(review_id) WHERE kind='receipt';

CREATE FUNCTION check_review_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target_id uuid;
BEGIN
    IF TG_TABLE_NAME = 'reviews' THEN
        target_id := NEW.id;
    ELSIF TG_OP = 'DELETE' THEN
        target_id := OLD.review_id;
    ELSE
        target_id := NEW.review_id;
        IF TG_OP = 'UPDATE' AND OLD.review_id <> NEW.review_id THEN
            RAISE EXCEPTION 'review media cannot move between reviews' USING ERRCODE='23514';
        END IF;
    END IF;
    IF EXISTS (SELECT 1 FROM reviews WHERE id=target_id AND status='published') THEN
        IF (SELECT count(*) FROM review_media WHERE review_id=target_id AND kind='receipt') <> 1
           OR (SELECT count(*) FROM review_media WHERE review_id=target_id AND kind='visit_photo') < 1 THEN
            RAISE EXCEPTION 'published review needs receipt and visit photo'
                USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER reviews_evidence_guard
    AFTER INSERT OR UPDATE OF status ON reviews DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_review_evidence();
CREATE CONSTRAINT TRIGGER review_media_evidence_guard
    AFTER INSERT OR UPDATE OR DELETE ON review_media DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_review_evidence();

CREATE TABLE review_revisions (
    id uuid PRIMARY KEY,
    review_id uuid NOT NULL REFERENCES reviews(id),
    edited_by_account_id uuid NOT NULL REFERENCES accounts(id),
    request_key uuid NOT NULL,
    event_type varchar(20) NOT NULL CHECK (event_type IN ('created','edited','deleted')),
    rating integer NOT NULL CHECK (rating BETWEEN 1 AND 5),
    body_snapshot text NOT NULL CHECK (length(btrim(body_snapshot)) > 0),
    receipt_asset_id uuid NOT NULL REFERENCES media_assets(id),
    photo_asset_ids jsonb NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (review_id,request_key)
);
CREATE INDEX review_revisions_review_time_idx ON review_revisions(review_id,changed_at);

-- Reserved for a later public-reply policy. No API writes to this table yet.
CREATE TABLE review_replies (
    id uuid PRIMARY KEY,
    review_id uuid NOT NULL UNIQUE REFERENCES reviews(id),
    author_account_id uuid NOT NULL REFERENCES accounts(id),
    body text NOT NULL CHECK (length(btrim(body)) > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
