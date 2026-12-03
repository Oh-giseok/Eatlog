-- C01-C05 / M01-M03: store catalog, customer identity boundary and seating.
-- Business policy values are stored per version; this migration does not choose them.
ALTER TABLE stores
    ADD COLUMN introduction text,
    ADD COLUMN latitude numeric(10,7) CHECK (latitude BETWEEN -90 AND 90),
    ADD COLUMN longitude numeric(10,7) CHECK (longitude BETWEEN -180 AND 180),
    ADD COLUMN contact_phone varchar(120);

CREATE TABLE media_assets (
    id uuid PRIMARY KEY,
    owner_account_id uuid REFERENCES accounts(id),
    store_id uuid REFERENCES stores(id),
    storage_key text NOT NULL,
    mime_type varchar(120) NOT NULL,
    byte_size bigint NOT NULL CHECK (byte_size >= 0),
    original_name varchar(120) NOT NULL,
    expires_at timestamptz,
    status varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, store_id)
);

CREATE TABLE store_images (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    asset_id uuid NOT NULL,
    display_order integer NOT NULL CHECK (display_order >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (asset_id, store_id) REFERENCES media_assets(id, store_id),
    UNIQUE (store_id, asset_id),
    UNIQUE (store_id, display_order)
);

CREATE TABLE food_categories (
    id uuid PRIMARY KEY,
    name varchar(120) NOT NULL,
    parent_id uuid REFERENCES food_categories(id),
    status varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (parent_id IS DISTINCT FROM id)
);

CREATE TABLE store_food_categories (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    food_category_id uuid NOT NULL REFERENCES food_categories(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (store_id, food_category_id)
);

CREATE TABLE menu_items (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    food_category_id uuid REFERENCES food_categories(id),
    image_asset_id uuid,
    name varchar(120) NOT NULL,
    description text,
    current_price numeric(12,2) NOT NULL CHECK (current_price >= 0),
    currency varchar(120) NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (image_asset_id, store_id) REFERENCES media_assets(id, store_id),
    UNIQUE (id, store_id)
);
CREATE INDEX menu_items_store_active_idx ON menu_items(store_id, is_active);

CREATE TABLE operating_hours (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    weekday integer NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    period_kind varchar(120) NOT NULL,
    starts_at time NOT NULL,
    ends_at time NOT NULL,
    crosses_midnight boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (starts_at <> ends_at)
);

CREATE TABLE operating_exceptions (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    service_date date NOT NULL,
    is_closed boolean NOT NULL,
    starts_at time,
    ends_at time,
    note text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((starts_at IS NULL) = (ends_at IS NULL)),
    CHECK (NOT is_closed OR starts_at IS NULL)
);
CREATE INDEX operating_exceptions_store_date_idx ON operating_exceptions(store_id, service_date);

CREATE TABLE operating_policies (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    version integer NOT NULL CHECK (version > 0),
    reservation_enabled boolean NOT NULL,
    waitlist_enabled boolean NOT NULL,
    confirmation_mode varchar(120) NOT NULL,
    booking_unit varchar(120) NOT NULL,
    slot_minutes integer CHECK (slot_minutes > 0),
    occupancy_minutes integer CHECK (occupancy_minutes > 0),
    no_show_grace_minutes integer CHECK (no_show_grace_minutes >= 0),
    waitlist_call_grace_minutes integer CHECK (waitlist_call_grace_minutes >= 0),
    cancellation_rule jsonb,
    effective_from timestamptz NOT NULL,
    effective_to timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (effective_to IS NULL OR effective_from < effective_to),
    UNIQUE (store_id, version),
    UNIQUE (id, store_id)
);

CREATE TABLE seating_resources (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    parent_resource_id uuid,
    resource_kind varchar(120) NOT NULL,
    label varchar(120) NOT NULL,
    min_capacity integer NOT NULL CHECK (min_capacity > 0),
    max_capacity integer NOT NULL,
    features jsonb,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (max_capacity >= min_capacity),
    CHECK (parent_resource_id IS DISTINCT FROM id),
    FOREIGN KEY (parent_resource_id, store_id) REFERENCES seating_resources(id, store_id),
    UNIQUE (store_id, label),
    UNIQUE (id, store_id)
);

CREATE TABLE floor_plan_versions (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    version integer NOT NULL CHECK (version > 0),
    status varchar(120) NOT NULL,
    canvas_width integer NOT NULL CHECK (canvas_width > 0),
    canvas_height integer NOT NULL CHECK (canvas_height > 0),
    effective_from timestamptz,
    effective_to timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (effective_from IS NULL OR effective_to IS NULL OR effective_from < effective_to),
    UNIQUE (store_id, version),
    UNIQUE (id, store_id)
);

CREATE TABLE floor_plan_placements (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    floor_plan_id uuid NOT NULL,
    resource_id uuid NOT NULL,
    x numeric(10,2) NOT NULL,
    y numeric(10,2) NOT NULL,
    width numeric(10,2) NOT NULL CHECK (width > 0),
    height numeric(10,2) NOT NULL CHECK (height > 0),
    rotation numeric(7,2) NOT NULL,
    shape_code varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (floor_plan_id, store_id) REFERENCES floor_plan_versions(id, store_id),
    FOREIGN KEY (resource_id, store_id) REFERENCES seating_resources(id, store_id),
    UNIQUE (floor_plan_id, resource_id),
    UNIQUE (floor_plan_id, resource_id, store_id)
);

CREATE TABLE seating_blocks (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    resource_id uuid,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    reason text NOT NULL,
    created_by_account_id uuid REFERENCES accounts(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (starts_at < ends_at),
    FOREIGN KEY (resource_id, store_id) REFERENCES seating_resources(id, store_id)
);
CREATE INDEX seating_blocks_store_time_idx ON seating_blocks(store_id, starts_at, ends_at);

CREATE TABLE store_customers (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    current_account_id uuid REFERENCES accounts(id),
    display_name varchar(120),
    phone_cipher text,
    phone_lookup_hash varchar(120),
    phone_verified_at timestamptz,
    status varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (store_id, current_account_id),
    UNIQUE (id, store_id)
);
