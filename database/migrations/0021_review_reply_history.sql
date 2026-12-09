-- Store replies belong to the same store as their review. Keep an audit trail
-- when a reply changes or is withdrawn; deleted replies never appear publicly.
ALTER TABLE review_replies ADD COLUMN store_id uuid;
UPDATE review_replies AS rr SET store_id = r.store_id
  FROM reviews AS r WHERE r.id = rr.review_id;
ALTER TABLE review_replies ALTER COLUMN store_id SET NOT NULL;
ALTER TABLE review_replies
  ADD CONSTRAINT review_replies_review_store_fk
  FOREIGN KEY (review_id, store_id) REFERENCES reviews(id, store_id);
ALTER TABLE review_replies
  ADD COLUMN status varchar(20) NOT NULL DEFAULT 'published'
  CHECK (status IN ('published', 'deleted'));
ALTER TABLE review_replies ADD COLUMN deleted_at timestamptz;
ALTER TABLE review_replies
  ADD CONSTRAINT review_replies_deleted_at_check
  CHECK ((status = 'deleted') = (deleted_at IS NOT NULL));

CREATE TABLE review_reply_revisions (
    id uuid PRIMARY KEY,
    reply_id uuid NOT NULL REFERENCES review_replies(id),
    actor_account_id uuid NOT NULL REFERENCES accounts(id),
    request_key uuid NOT NULL,
    event_type varchar(20) NOT NULL CHECK (event_type IN ('created', 'edited', 'deleted')),
    body_snapshot text NOT NULL CHECK (length(btrim(body_snapshot)) > 0),
    changed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (reply_id, request_key)
);
CREATE INDEX review_reply_revisions_time_idx
  ON review_reply_revisions(reply_id, changed_at, id);
