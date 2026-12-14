-- M01/C01: shared cuisine choices for store setup and customer discovery.
-- '전체' is a search filter, not a store category.
INSERT INTO food_categories (id, name, status)
SELECT gen_random_uuid(), choices.name, 'active'
FROM (VALUES ('한식'), ('중식'), ('일식'), ('양식'), ('분식')) AS choices(name)
WHERE NOT EXISTS (
    SELECT 1 FROM food_categories AS existing
    WHERE existing.name = choices.name AND existing.parent_id IS NULL
      AND existing.status = 'active'
);
