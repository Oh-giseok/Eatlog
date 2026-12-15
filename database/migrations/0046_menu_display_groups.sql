ALTER TABLE menu_items
    ADD COLUMN menu_kind text NOT NULL DEFAULT 'food',
    ADD COLUMN menu_group text NOT NULL DEFAULT '기본 메뉴',
    ADD COLUMN is_best boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT menu_items_kind_ck CHECK (menu_kind IN ('food','side','drink','alcohol')),
    ADD CONSTRAINT menu_items_group_ck CHECK (char_length(btrim(menu_group)) BETWEEN 1 AND 40),
    ADD CONSTRAINT menu_items_best_active_ck CHECK (NOT is_best OR is_active),
    ADD CONSTRAINT menu_items_representative_visible_ck
        CHECK (NOT is_representative OR menu_kind IN ('food','side'));

CREATE UNIQUE INDEX menu_items_best_per_group_uq
    ON menu_items(store_id, menu_kind, lower(btrim(menu_group))) WHERE is_best;
