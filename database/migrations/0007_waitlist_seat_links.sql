-- C05-C07 / M04-M05: keep a called waitlist party's table in the same
-- allocation ledger used by customer reservations and actual visits.
ALTER TABLE seat_allocations
    ADD COLUMN waitlist_entry_id uuid,
    ADD CONSTRAINT seat_allocations_waitlist_store_fk
        FOREIGN KEY (waitlist_entry_id, store_id) REFERENCES waitlist_entries(id, store_id);

-- 0005 required a reservation or visit. A called party has neither until entry.
ALTER TABLE seat_allocations DROP CONSTRAINT seat_allocations_check1;
ALTER TABLE seat_allocations
    ADD CONSTRAINT seat_allocations_source_required
        CHECK (reservation_id IS NOT NULL OR waitlist_entry_id IS NOT NULL OR visit_id IS NOT NULL),
    ADD CONSTRAINT seat_allocations_one_booking_source
        CHECK (reservation_id IS NULL OR waitlist_entry_id IS NULL);

CREATE UNIQUE INDEX seat_allocations_one_blocking_waitlist_entry_uq
    ON seat_allocations(waitlist_entry_id)
    WHERE waitlist_entry_id IS NOT NULL AND is_blocking;
CREATE INDEX seat_allocations_waitlist_history_idx
    ON seat_allocations(waitlist_entry_id, created_at) WHERE waitlist_entry_id IS NOT NULL;

-- When a called party enters, reuse its blocking allocation and attach the
-- actual visit. The visit must be for that same waitlist entry and store.
CREATE FUNCTION check_waitlist_allocation_visit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.waitlist_entry_id IS NOT NULL AND NEW.visit_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM visits v
        WHERE v.id = NEW.visit_id AND v.store_id = NEW.store_id
          AND v.waitlist_entry_id = NEW.waitlist_entry_id
    ) THEN
        RAISE EXCEPTION 'visit and waitlist entry do not describe the same arrival'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER seat_allocation_waitlist_visit_guard
    BEFORE INSERT OR UPDATE OF waitlist_entry_id, visit_id, store_id ON seat_allocations
    FOR EACH ROW EXECUTE FUNCTION check_waitlist_allocation_visit();

-- A late app reservation holder may explicitly make a new waitlist request.
-- Preserve the original reservation and require the same store and account.
ALTER TABLE reservations
    ADD CONSTRAINT reservations_id_store_booker_uq UNIQUE (id, store_id, booked_by_account_id);
ALTER TABLE waitlist_entries
    ADD COLUMN origin_reservation_id uuid,
    ADD CONSTRAINT waitlist_origin_requires_app_account
        CHECK (origin_reservation_id IS NULL OR requested_by_account_id IS NOT NULL),
    ADD CONSTRAINT waitlist_origin_reservation_owner_fk
        FOREIGN KEY (origin_reservation_id, store_id, requested_by_account_id)
        REFERENCES reservations(id, store_id, booked_by_account_id);
CREATE INDEX waitlist_origin_reservation_idx ON waitlist_entries(origin_reservation_id)
    WHERE origin_reservation_id IS NOT NULL;
