-- C13/M16: account-owned conversations. Expiry is fixed at creation + 30 days.
CREATE TABLE ai_sessions (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    request_key uuid NOT NULL,
    mode varchar(12) NOT NULL CHECK (mode IN ('customer','merchant')),
    store_id uuid REFERENCES stores(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT (now() + interval '30 days'),
    CHECK ((mode='merchant') = (store_id IS NOT NULL)),
    CHECK (expires_at > created_at AND expires_at <= created_at + interval '30 days'),
    UNIQUE (account_id,request_key)
);
CREATE INDEX ai_sessions_owner_time_idx ON ai_sessions(account_id,created_at DESC);
CREATE INDEX ai_sessions_expiry_idx ON ai_sessions(expires_at);

CREATE TABLE ai_turns (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES ai_sessions(id) ON DELETE CASCADE,
    request_key uuid NOT NULL,
    request_digest char(64) NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('pending','completed','failed')),
    response_json jsonb,
    error_code varchar(80),
    error_status integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    CHECK ((status='pending' AND response_json IS NULL AND error_code IS NULL AND error_status IS NULL AND completed_at IS NULL)
        OR (status='completed' AND response_json IS NOT NULL AND error_code IS NULL AND error_status IS NULL AND completed_at IS NOT NULL)
        OR (status='failed' AND response_json IS NULL AND error_code IS NOT NULL AND error_status IS NOT NULL AND error_status BETWEEN 400 AND 599 AND completed_at IS NOT NULL)),
    UNIQUE (session_id,request_key),
    UNIQUE (id,session_id)
);
CREATE UNIQUE INDEX ai_one_pending_turn_per_session_idx ON ai_turns(session_id)
    WHERE status='pending';

CREATE TABLE ai_messages (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES ai_sessions(id) ON DELETE CASCADE,
    turn_id uuid NOT NULL,
    sequence bigint NOT NULL CHECK (sequence > 0),
    role varchar(12) NOT NULL CHECK (role IN ('user','assistant')),
    content text NOT NULL CHECK (length(btrim(content)) > 0 AND length(content) <= 10000),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (turn_id,session_id) REFERENCES ai_turns(id,session_id) ON DELETE CASCADE,
    UNIQUE (session_id,sequence),
    UNIQUE (turn_id,role)
);
CREATE INDEX ai_messages_session_order_idx ON ai_messages(session_id,sequence);
