-- C12/M11: customer complaints and staff replies.
CREATE TABLE complaints (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    submitted_by_account_id uuid NOT NULL REFERENCES accounts(id),
    visit_id uuid,
    request_key uuid NOT NULL,
    subject varchar(120) NOT NULL CHECK (length(btrim(subject)) > 0),
    body text NOT NULL CHECK (length(btrim(body)) > 0),
    status varchar(20) NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
    resolved_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'resolved') = (resolved_at IS NOT NULL)),
    FOREIGN KEY (visit_id,store_id) REFERENCES visits(id,store_id),
    UNIQUE (submitted_by_account_id,request_key),
    UNIQUE (id,store_id)
);
CREATE INDEX complaints_store_created_idx ON complaints(store_id,created_at DESC);
CREATE INDEX complaints_account_created_idx ON complaints(submitted_by_account_id,created_at DESC);

CREATE TABLE complaint_messages (
    id uuid PRIMARY KEY,
    complaint_id uuid NOT NULL REFERENCES complaints(id),
    author_account_id uuid NOT NULL REFERENCES accounts(id),
    request_key uuid NOT NULL,
    visibility varchar(20) NOT NULL CHECK (visibility IN ('public','internal')),
    body text NOT NULL CHECK (length(btrim(body)) > 0),
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (visibility = 'internal' OR published_at IS NOT NULL),
    UNIQUE (complaint_id,author_account_id,request_key)
);
CREATE INDEX complaint_messages_complaint_time_idx ON complaint_messages(complaint_id,created_at);

CREATE TABLE complaint_events (
    id uuid PRIMARY KEY,
    complaint_id uuid NOT NULL REFERENCES complaints(id),
    actor_account_id uuid NOT NULL REFERENCES accounts(id),
    event_type varchar(40) NOT NULL,
    from_status varchar(20),
    to_status varchar(20),
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX complaint_events_complaint_time_idx ON complaint_events(complaint_id,occurred_at);
