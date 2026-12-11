-- Reservation setup time is versioned per store. Existing reservations keep their
-- previous zero-minute setup contract; newly created bookings snapshot the policy.
ALTER TABLE operating_policies
    ADD COLUMN reservation_setup_minutes integer NOT NULL DEFAULT 30
    CHECK (reservation_setup_minutes IN (15,30,45,60));

ALTER TABLE reservations
    ADD COLUMN reservation_setup_minutes integer NOT NULL DEFAULT 0
    CHECK (reservation_setup_minutes IN (0,15,30,45,60));

ALTER TABLE pos_arrivals
    ADD COLUMN early_occupied_at timestamptz;

CREATE INDEX reservations_upcoming_table_idx
    ON reservations(store_id,scheduled_start)
    WHERE status='confirmed';
