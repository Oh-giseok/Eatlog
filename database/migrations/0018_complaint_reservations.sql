-- A complaint may reference an owned app reservation before a visit exists.
ALTER TABLE complaints
    ADD COLUMN reservation_id uuid,
    ADD CONSTRAINT complaints_one_context_ck
        CHECK (visit_id IS NULL OR reservation_id IS NULL),
    ADD CONSTRAINT complaints_reservation_store_fk
        FOREIGN KEY (reservation_id,store_id) REFERENCES reservations(id,store_id);
CREATE INDEX complaints_reservation_idx ON complaints(reservation_id)
    WHERE reservation_id IS NOT NULL;
