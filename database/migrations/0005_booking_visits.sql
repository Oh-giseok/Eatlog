-- C05-C08 / M04-M05: shared reservation, queue and actual-visit identities.
CREATE TABLE reservations (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    store_customer_id uuid,
    booked_by_account_id uuid REFERENCES accounts(id),
    recorded_by_account_id uuid REFERENCES accounts(id),
    policy_id uuid NOT NULL,
    party_size integer NOT NULL CHECK (party_size > 0),
    scheduled_start timestamptz NOT NULL,
    scheduled_end timestamptz NOT NULL,
    contact_name_snapshot varchar(120),
    contact_phone_snapshot text,
    status varchar(120) NOT NULL,
    cancelled_at timestamptz,
    no_show_assessed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (scheduled_start < scheduled_end),
    FOREIGN KEY (store_customer_id, store_id) REFERENCES store_customers(id, store_id),
    FOREIGN KEY (policy_id, store_id) REFERENCES operating_policies(id, store_id),
    UNIQUE (id, store_id)
);
CREATE INDEX reservations_account_time_idx ON reservations(booked_by_account_id, scheduled_start DESC);
CREATE INDEX reservations_store_time_idx ON reservations(store_id, scheduled_start);

CREATE TABLE reservation_events (
    id uuid PRIMARY KEY,
    reservation_id uuid NOT NULL REFERENCES reservations(id),
    actor_account_id uuid REFERENCES accounts(id),
    event_type varchar(120) NOT NULL,
    from_status varchar(120),
    to_status varchar(120) NOT NULL,
    changed_fields jsonb,
    reason text,
    occurred_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX reservation_events_reservation_time_idx ON reservation_events(reservation_id, occurred_at);

CREATE TABLE waitlist_entries (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    store_customer_id uuid,
    requested_by_account_id uuid REFERENCES accounts(id),
    policy_id uuid NOT NULL,
    service_date date NOT NULL,
    queue_number integer NOT NULL CHECK (queue_number > 0),
    party_size integer NOT NULL CHECK (party_size > 0),
    requested_resource_kind varchar(120),
    contact_snapshot text,
    status varchar(120) NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    registered_at timestamptz NOT NULL,
    called_at timestamptz,
    admitted_at timestamptz,
    cancelled_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (store_customer_id, store_id) REFERENCES store_customers(id, store_id),
    FOREIGN KEY (policy_id, store_id) REFERENCES operating_policies(id, store_id),
    UNIQUE (store_id, service_date, queue_number),
    UNIQUE (id, store_id)
);
CREATE INDEX waitlist_entries_account_time_idx ON waitlist_entries(requested_by_account_id, registered_at DESC);
CREATE INDEX waitlist_entries_store_queue_idx ON waitlist_entries(store_id, service_date, status, queue_number);
CREATE UNIQUE INDEX waitlist_one_active_account_per_store_uq
    ON waitlist_entries(store_id, requested_by_account_id)
    WHERE is_active AND requested_by_account_id IS NOT NULL;

CREATE TABLE waitlist_events (
    id uuid PRIMARY KEY,
    waitlist_entry_id uuid NOT NULL REFERENCES waitlist_entries(id),
    actor_account_id uuid REFERENCES accounts(id),
    event_type varchar(120) NOT NULL,
    from_status varchar(120),
    to_status varchar(120) NOT NULL,
    occurred_at timestamptz NOT NULL,
    note text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX waitlist_events_entry_time_idx ON waitlist_events(waitlist_entry_id, occurred_at);

CREATE TABLE visits (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    reservation_id uuid UNIQUE,
    waitlist_entry_id uuid UNIQUE,
    party_size integer NOT NULL CHECK (party_size > 0),
    entry_channel varchar(120) NOT NULL,
    arrived_at timestamptz NOT NULL,
    completed_at timestamptz,
    status varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (reservation_id IS NULL OR waitlist_entry_id IS NULL),
    CHECK (completed_at IS NULL OR arrived_at <= completed_at),
    FOREIGN KEY (reservation_id, store_id) REFERENCES reservations(id, store_id),
    FOREIGN KEY (waitlist_entry_id, store_id) REFERENCES waitlist_entries(id, store_id),
    UNIQUE (id, store_id),
    UNIQUE (id, store_id, reservation_id)
);
CREATE INDEX visits_store_arrived_idx ON visits(store_id, arrived_at DESC);

CREATE TABLE visit_customers (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    visit_id uuid NOT NULL,
    store_customer_id uuid NOT NULL,
    party_role varchar(120) NOT NULL,
    confirmed_by_account_id uuid REFERENCES accounts(id),
    confirmed_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (visit_id, store_id) REFERENCES visits(id, store_id),
    FOREIGN KEY (store_customer_id, store_id) REFERENCES store_customers(id, store_id),
    UNIQUE (visit_id, store_customer_id),
    UNIQUE (id, visit_id, store_id)
);

CREATE TABLE visit_events (
    id uuid PRIMARY KEY,
    visit_id uuid NOT NULL REFERENCES visits(id),
    actor_account_id uuid REFERENCES accounts(id),
    event_type varchar(120) NOT NULL,
    from_status varchar(120),
    to_status varchar(120) NOT NULL,
    occurred_at timestamptz NOT NULL,
    note text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX visit_events_visit_time_idx ON visit_events(visit_id, occurred_at);

-- Store-wide advisory lock serializes competing allocations and checks parent/child tables.
-- is_blocking is the storage-level occupancy flag; status wording remains a policy choice.
CREATE TABLE seat_allocations (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    resource_id uuid NOT NULL,
    floor_plan_id uuid NOT NULL,
    reservation_id uuid,
    visit_id uuid,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    occupied_at timestamptz,
    released_at timestamptz,
    status varchar(120) NOT NULL,
    is_blocking boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (starts_at < ends_at),
    CHECK (reservation_id IS NOT NULL OR visit_id IS NOT NULL),
    FOREIGN KEY (resource_id, store_id) REFERENCES seating_resources(id, store_id),
    FOREIGN KEY (floor_plan_id, resource_id, store_id) REFERENCES floor_plan_placements(floor_plan_id, resource_id, store_id),
    FOREIGN KEY (reservation_id, store_id) REFERENCES reservations(id, store_id),
    FOREIGN KEY (visit_id, store_id) REFERENCES visits(id, store_id)
);
CREATE INDEX seat_allocations_resource_time_idx ON seat_allocations(resource_id, starts_at, ends_at) WHERE is_blocking;

CREATE FUNCTION check_seat_allocation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.store_id::text, 0));
    IF NEW.reservation_id IS NOT NULL AND NEW.visit_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM visits v WHERE v.id = NEW.visit_id AND v.store_id = NEW.store_id
          AND v.reservation_id = NEW.reservation_id
    ) THEN
        RAISE EXCEPTION 'visit and reservation do not describe the same arrival' USING ERRCODE = '23514';
    END IF;
    IF NEW.is_blocking AND EXISTS (
        SELECT 1 FROM seat_allocations a
        JOIN seating_resources existing ON existing.id = a.resource_id
        JOIN seating_resources requested ON requested.id = NEW.resource_id
        WHERE a.store_id = NEW.store_id AND a.id <> NEW.id AND a.is_blocking
          AND tstzrange(a.starts_at, a.ends_at, '[)') && tstzrange(NEW.starts_at, NEW.ends_at, '[)')
          AND (existing.id = requested.id OR existing.parent_resource_id = requested.id
               OR requested.parent_resource_id = existing.id)
    ) THEN
        RAISE EXCEPTION 'seat allocation overlaps a blocking allocation' USING ERRCODE = '23P01';
    END IF;
    IF NEW.is_blocking AND EXISTS (
        SELECT 1 FROM seating_blocks b
        JOIN seating_resources requested ON requested.id = NEW.resource_id
        LEFT JOIN seating_resources blocked ON blocked.id = b.resource_id
        WHERE b.store_id = NEW.store_id
          AND tstzrange(b.starts_at, b.ends_at, '[)') && tstzrange(NEW.starts_at, NEW.ends_at, '[)')
          AND (b.resource_id IS NULL OR b.resource_id = requested.id
               OR blocked.parent_resource_id = requested.id OR requested.parent_resource_id = blocked.id)
    ) THEN
        RAISE EXCEPTION 'seat allocation overlaps a seating block' USING ERRCODE = '23P01';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER seat_allocation_guard BEFORE INSERT OR UPDATE OF store_id, resource_id, floor_plan_id,
    reservation_id, visit_id, starts_at, ends_at, is_blocking ON seat_allocations
    FOR EACH ROW EXECUTE FUNCTION check_seat_allocation();

CREATE FUNCTION check_seating_block() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.store_id::text, 0));
    IF EXISTS (
        SELECT 1 FROM seat_allocations a
        JOIN seating_resources allocated ON allocated.id = a.resource_id
        LEFT JOIN seating_resources blocked ON blocked.id = NEW.resource_id
        WHERE a.store_id = NEW.store_id AND a.is_blocking
          AND tstzrange(a.starts_at, a.ends_at, '[)') && tstzrange(NEW.starts_at, NEW.ends_at, '[)')
          AND (NEW.resource_id IS NULL OR allocated.id = NEW.resource_id
               OR allocated.parent_resource_id = NEW.resource_id
               OR blocked.parent_resource_id = allocated.id)
    ) THEN
        RAISE EXCEPTION 'seating block overlaps a blocking allocation' USING ERRCODE = '23P01';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER seating_block_guard BEFORE INSERT OR UPDATE OF store_id, resource_id, starts_at, ends_at
    ON seating_blocks FOR EACH ROW EXECUTE FUNCTION check_seating_block();
