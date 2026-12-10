-- Stable receipt numbers are assigned by the booking and POS write paths.
-- Historical receipts keep their original identifiers and no invented sequence.
CREATE TABLE pos_arrivals (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    kind varchar(20) NOT NULL CHECK (kind IN ('walk_in','reservation','waitlist')),
    business_date date NOT NULL,
    receipt_number integer CHECK (receipt_number > 0),
    kind_number integer CHECK (kind_number > 0),
    party_size integer NOT NULL CHECK (party_size > 0),
    display_name varchar(120),
    reservation_id uuid,
    waitlist_entry_id uuid,
    visit_id uuid,
    registered_at timestamptz NOT NULL,
    called_at timestamptz,
    call_expires_at timestamptz,
    cancelled_at timestamptz,
    cancellation_reason varchar(120),
    source_key varchar(120),
    CHECK ((kind='reservation') = (reservation_id IS NOT NULL)),
    CHECK ((kind='waitlist') = (waitlist_entry_id IS NOT NULL)),
    CHECK ((called_at IS NULL) = (call_expires_at IS NULL)),
    CHECK (call_expires_at > called_at),
    CHECK ((cancelled_at IS NULL) = (cancellation_reason IS NULL)),
    CHECK ((receipt_number IS NULL) = (kind_number IS NULL)),
    UNIQUE (id,store_id),
    UNIQUE (store_id,business_date,receipt_number),
    UNIQUE (store_id,business_date,kind,kind_number),
    UNIQUE (reservation_id),
    UNIQUE (waitlist_entry_id),
    UNIQUE (visit_id),
    FOREIGN KEY (reservation_id,store_id) REFERENCES reservations(id,store_id),
    FOREIGN KEY (waitlist_entry_id,store_id) REFERENCES waitlist_entries(id,store_id),
    FOREIGN KEY (visit_id,store_id) REFERENCES visits(id,store_id)
);
CREATE UNIQUE INDEX pos_arrivals_source_key_uq ON pos_arrivals(store_id,source_key) WHERE source_key IS NOT NULL;

ALTER TABLE seat_allocations
    ADD COLUMN pos_arrival_id uuid,
    ADD FOREIGN KEY (pos_arrival_id,store_id) REFERENCES pos_arrivals(id,store_id);
ALTER TABLE seat_allocations DROP CONSTRAINT seat_allocations_source_required;
ALTER TABLE seat_allocations ADD CONSTRAINT seat_allocations_source_required
    CHECK (num_nonnulls(reservation_id,waitlist_entry_id,visit_id,pos_arrival_id) > 0);
CREATE UNIQUE INDEX seat_allocations_blocking_pos_arrival_uq
    ON seat_allocations(pos_arrival_id) WHERE pos_arrival_id IS NOT NULL AND is_blocking;
