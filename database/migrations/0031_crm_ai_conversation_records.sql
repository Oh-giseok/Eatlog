-- M16: keep the CRM conversation card after the 30-day message retention period.
-- No conversation body or AI response is copied into this table.
CREATE TABLE crm_ai_conversation_records (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts(id),
    store_id uuid NOT NULL REFERENCES stores(id),
    source_session_id uuid UNIQUE REFERENCES ai_sessions(id) ON DELETE SET NULL,
    category_id uuid,
    title varchar(80),
    has_messages boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    FOREIGN KEY (category_id, store_id)
      REFERENCES crm_ai_categories(id, store_id) ON DELETE SET NULL (category_id)
);
CREATE INDEX crm_ai_records_owner_time_idx
    ON crm_ai_conversation_records(account_id, store_id, created_at DESC);

INSERT INTO crm_ai_conversation_records
    (id, account_id, store_id, source_session_id, category_id, has_messages, created_at, expires_at)
SELECT s.id, s.account_id, s.store_id, s.id, c.category_id,
       EXISTS (SELECT 1 FROM ai_messages m WHERE m.session_id=s.id AND m.role='user'),
       s.created_at, s.expires_at
FROM ai_sessions s
LEFT JOIN crm_ai_conversation_categories c ON c.session_id=s.id
WHERE s.mode='merchant';

CREATE FUNCTION crm_ai_record_on_session() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.mode='merchant' THEN
        INSERT INTO crm_ai_conversation_records
            (id, account_id, store_id, source_session_id, created_at, expires_at)
        VALUES (NEW.id, NEW.account_id, NEW.store_id, NEW.id, NEW.created_at, NEW.expires_at);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER crm_ai_record_session_insert
    AFTER INSERT ON ai_sessions FOR EACH ROW EXECUTE FUNCTION crm_ai_record_on_session();

CREATE FUNCTION crm_ai_record_on_message() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.role='user' THEN
        UPDATE crm_ai_conversation_records SET has_messages=true WHERE source_session_id=NEW.session_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER crm_ai_record_message_insert
    AFTER INSERT ON ai_messages FOR EACH ROW EXECUTE FUNCTION crm_ai_record_on_message();
