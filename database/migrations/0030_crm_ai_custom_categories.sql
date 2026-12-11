-- M13/M16: store-owned, editable conversation categories.
-- Conversation assignments expire with ai_sessions; the category names remain.
CREATE TABLE crm_ai_categories (
    id uuid PRIMARY KEY,
    store_id uuid NOT NULL REFERENCES stores(id),
    name varchar(60) NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
    created_by_account_id uuid REFERENCES accounts(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, store_id)
);
CREATE UNIQUE INDEX crm_ai_categories_store_name_key
    ON crm_ai_categories(store_id, lower(btrim(name)));

-- Preserve labels from the original fixed-category design in upgraded databases.
INSERT INTO crm_ai_categories(id, store_id, name)
SELECT gen_random_uuid(), existing.store_id,
       CASE existing.category_code
         WHEN 'sales' THEN '매출'
         WHEN 'visits' THEN '방문'
         WHEN 'booking_waitlist' THEN '예약·웨이팅'
       END
FROM (SELECT DISTINCT store_id, category_code FROM crm_ai_conversation_categories) existing
ON CONFLICT DO NOTHING;

ALTER TABLE crm_ai_conversation_categories ADD COLUMN category_id uuid;
UPDATE crm_ai_conversation_categories assignment
SET category_id = category.id
FROM crm_ai_categories category
WHERE category.store_id = assignment.store_id
  AND category.name = CASE assignment.category_code
    WHEN 'sales' THEN '매출'
    WHEN 'visits' THEN '방문'
    WHEN 'booking_waitlist' THEN '예약·웨이팅'
  END;
ALTER TABLE crm_ai_conversation_categories
    ALTER COLUMN category_id SET NOT NULL,
    DROP COLUMN category_code,
    ADD CONSTRAINT crm_ai_assignment_category_scope_fk
      FOREIGN KEY (category_id, store_id)
      REFERENCES crm_ai_categories(id, store_id) ON DELETE CASCADE;
CREATE INDEX crm_ai_assignment_owner_folder_idx
    ON crm_ai_conversation_categories(account_id, store_id, category_id, assigned_at DESC);
