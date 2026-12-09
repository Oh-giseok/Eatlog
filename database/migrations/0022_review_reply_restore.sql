-- A withdrawn merchant reply can be published again on the same review.
-- The unique review_id still permits only one visible reply at a time.
ALTER TABLE review_reply_revisions
  DROP CONSTRAINT review_reply_revisions_event_type_check;
ALTER TABLE review_reply_revisions
  ADD CONSTRAINT review_reply_revisions_event_type_check
  CHECK (event_type IN ('created', 'edited', 'deleted', 'restored'));
