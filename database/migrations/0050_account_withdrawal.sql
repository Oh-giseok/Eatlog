-- A03. A pending request stays reversible until the scheduled instant.
ALTER TABLE accounts ADD COLUMN withdrawal_due_at timestamptz;
CREATE INDEX accounts_due_withdrawal_idx ON accounts (withdrawal_due_at)
    WHERE status = 'active' AND withdrawal_due_at IS NOT NULL;
