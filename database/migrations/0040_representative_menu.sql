ALTER TABLE menu_items
    ADD COLUMN is_representative boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT menu_items_representative_sellable
        CHECK (NOT is_representative OR (is_active AND currency = 'KRW'));

CREATE UNIQUE INDEX menu_items_one_representative_per_store
    ON menu_items(store_id) WHERE is_representative;
