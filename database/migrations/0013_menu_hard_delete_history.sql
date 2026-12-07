-- M01/M06: retain the original menu ID for order history and idempotent retries
-- after a store owner permanently removes a menu catalog row.
ALTER TABLE sales_order_items ADD COLUMN menu_item_id_snapshot uuid;

UPDATE sales_order_items
SET menu_item_id_snapshot = menu_item_id
WHERE menu_item_id IS NOT NULL;

CREATE FUNCTION fill_order_menu_id_snapshot() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.menu_item_id IS NOT NULL AND NEW.menu_item_id_snapshot IS NULL THEN
        NEW.menu_item_id_snapshot := NEW.menu_item_id;
    END IF;
    IF NEW.menu_item_id IS NOT NULL
       AND NEW.menu_item_id_snapshot IS DISTINCT FROM NEW.menu_item_id THEN
        RAISE EXCEPTION 'order menu ID snapshot does not match active menu ID'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_order_items_menu_id_snapshot_trigger
BEFORE INSERT OR UPDATE OF menu_item_id, menu_item_id_snapshot ON sales_order_items
FOR EACH ROW EXECUTE FUNCTION fill_order_menu_id_snapshot();

ALTER TABLE sales_order_items
    ADD CONSTRAINT sales_order_items_menu_id_snapshot_ck
    CHECK (menu_item_id IS NULL OR menu_item_id_snapshot = menu_item_id);
