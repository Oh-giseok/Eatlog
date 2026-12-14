-- A reservation start is an inbox reminder, not an admission or a no-show.
CREATE UNIQUE INDEX reservation_events_one_start_call_uq
    ON reservation_events(reservation_id) WHERE event_type='reservation_start_called';

CREATE OR REPLACE FUNCTION notify_reservation_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event_type IN ('reservation_created', 'reservation_changed',
                          'reservation_cancelled', 'reservation_cancelled_by_store',
                          'reservation_start_called', 'reservation_grace_expired', 'reservation_no_show') THEN
        INSERT INTO notifications(id, account_id, store_id, source_type, source_id, event_type, created_at)
        SELECT NEW.id, r.booked_by_account_id, r.store_id, 'reservation', r.id,
               NEW.event_type, NEW.occurred_at
        FROM reservations r WHERE r.id=NEW.reservation_id AND r.booked_by_account_id IS NOT NULL;
    END IF;
    RETURN NEW;
END $$;
