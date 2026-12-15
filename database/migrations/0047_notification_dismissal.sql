ALTER TABLE notifications ADD COLUMN dismissed_at timestamptz;

CREATE INDEX notifications_visible_inbox_idx
    ON notifications (account_id, created_at DESC, id DESC)
    WHERE dismissed_at IS NULL;
