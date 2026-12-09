-- App inbox for authenticated customers; event triggers keep writes atomic and idempotent.
CREATE TABLE notifications (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    store_id uuid NOT NULL REFERENCES stores(id),
    source_type varchar(20) NOT NULL CHECK (source_type IN ('reservation', 'waitlist')),
    source_id uuid NOT NULL,
    event_type varchar(120) NOT NULL,
    created_at timestamptz NOT NULL,
    read_at timestamptz,
    UNIQUE (source_type, id)
);
CREATE INDEX notifications_account_time_idx ON notifications(account_id, created_at DESC, id DESC);

CREATE FUNCTION notify_reservation_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event_type IN ('reservation_created', 'reservation_changed',
                          'reservation_cancelled', 'reservation_cancelled_by_store',
                          'reservation_grace_expired', 'reservation_no_show') THEN
        INSERT INTO notifications(id, account_id, store_id, source_type, source_id, event_type, created_at)
        SELECT NEW.id, r.booked_by_account_id, r.store_id, 'reservation', r.id,
               NEW.event_type, NEW.occurred_at
        FROM reservations r WHERE r.id=NEW.reservation_id AND r.booked_by_account_id IS NOT NULL;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER reservation_event_notification AFTER INSERT ON reservation_events
    FOR EACH ROW EXECUTE FUNCTION notify_reservation_event();

CREATE FUNCTION notify_waitlist_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event_type IN ('waitlist_called', 'waitlist_recalled',
                          'waitlist_call_expired', 'waitlist_cancelled') THEN
        INSERT INTO notifications(id, account_id, store_id, source_type, source_id, event_type, created_at)
        SELECT NEW.id, w.requested_by_account_id, w.store_id, 'waitlist', w.id,
               NEW.event_type, NEW.occurred_at
        FROM waitlist_entries w WHERE w.id=NEW.waitlist_entry_id AND w.requested_by_account_id IS NOT NULL;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER waitlist_event_notification AFTER INSERT ON waitlist_events
    FOR EACH ROW EXECUTE FUNCTION notify_waitlist_event();
