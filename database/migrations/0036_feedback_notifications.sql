-- M11/M12: per-staff feedback reads and customer inbox events for public replies.
CREATE TABLE store_review_reads (
    store_id uuid NOT NULL REFERENCES stores(id),
    account_id uuid NOT NULL REFERENCES accounts(id),
    review_id uuid NOT NULL,
    read_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (account_id,review_id),
    FOREIGN KEY (review_id,store_id) REFERENCES reviews(id,store_id)
);
CREATE INDEX store_review_reads_store_account_idx ON store_review_reads(store_id,account_id);

CREATE TABLE store_complaint_reads (
    store_id uuid NOT NULL REFERENCES stores(id),
    account_id uuid NOT NULL REFERENCES accounts(id),
    complaint_id uuid NOT NULL,
    read_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (account_id,complaint_id),
    FOREIGN KEY (complaint_id,store_id) REFERENCES complaints(id,store_id)
);
CREATE INDEX store_complaint_reads_store_account_idx ON store_complaint_reads(store_id,account_id);

ALTER TABLE notifications DROP CONSTRAINT notifications_source_type_check;
ALTER TABLE notifications ADD CONSTRAINT notifications_source_type_check
    CHECK (source_type IN ('reservation','waitlist','complaint','review'));

CREATE FUNCTION notify_public_complaint_reply() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.visibility='public' THEN
        INSERT INTO notifications(id,account_id,store_id,source_type,source_id,event_type,created_at)
        SELECT NEW.id,c.submitted_by_account_id,c.store_id,'complaint',c.id,
               'complaint_replied',COALESCE(NEW.published_at,NEW.created_at)
        FROM complaints c WHERE c.id=NEW.complaint_id
          AND c.submitted_by_account_id<>NEW.author_account_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER complaint_public_reply_notification AFTER INSERT ON complaint_messages
    FOR EACH ROW EXECUTE FUNCTION notify_public_complaint_reply();

CREATE FUNCTION notify_review_reply_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event_type IN ('created','restored') THEN
        INSERT INTO notifications(id,account_id,store_id,source_type,source_id,event_type,created_at)
        SELECT NEW.id,r.account_id,r.store_id,'review',r.id,'review_replied',NEW.changed_at
        FROM review_replies rr JOIN reviews r ON r.id=rr.review_id
        WHERE rr.id=NEW.reply_id AND r.account_id<>NEW.actor_account_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER review_public_reply_notification AFTER INSERT ON review_reply_revisions
    FOR EACH ROW EXECUTE FUNCTION notify_review_reply_revision();
