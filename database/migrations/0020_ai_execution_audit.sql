-- Metadata only: no prompt, tool arguments, tool results or provider response bodies.
CREATE TABLE ai_execution_runs (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    mode varchar(12) NOT NULL CHECK (mode IN ('customer','merchant')),
    store_id uuid REFERENCES stores(id),
    status varchar(12) NOT NULL DEFAULT 'running' CHECK (status IN ('running','completed','failed')),
    model_calls integer NOT NULL DEFAULT 0 CHECK (model_calls >= 0),
    input_tokens integer NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens integer NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    error_code varchar(80),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    expires_at timestamptz NOT NULL DEFAULT (now() + interval '30 days'),
    CHECK ((mode='merchant') = (store_id IS NOT NULL)),
    CHECK (expires_at > started_at AND expires_at <= started_at + interval '30 days'),
    CHECK ((status='running' AND finished_at IS NULL AND error_code IS NULL)
        OR (status='completed' AND finished_at IS NOT NULL AND error_code IS NULL)
        OR (status='failed' AND finished_at IS NOT NULL AND error_code IS NOT NULL))
);
CREATE INDEX ai_execution_runs_expiry_idx ON ai_execution_runs(expires_at);
CREATE INDEX ai_execution_runs_owner_time_idx ON ai_execution_runs(account_id,started_at DESC);

CREATE TABLE ai_tool_events (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES ai_execution_runs(id) ON DELETE CASCADE,
    tool_name varchar(80) NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('completed','failed','duplicate')),
    error_code varchar(80),
    started_at timestamptz NOT NULL,
    finished_at timestamptz NOT NULL,
    CHECK (finished_at >= started_at),
    CHECK ((status='failed') = (error_code IS NOT NULL))
);
CREATE INDEX ai_tool_events_run_time_idx ON ai_tool_events(run_id,started_at);
