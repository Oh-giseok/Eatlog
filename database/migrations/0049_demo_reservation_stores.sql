-- Only the verified seed importer enrolls stores. CRM ownership always wins.
CREATE TABLE demo_reservation_stores (
    id uuid PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE
);
CREATE FUNCTION is_demo_store(target uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT FROM demo_reservation_stores WHERE id=target)
       AND NOT EXISTS (SELECT FROM store_staff WHERE store_id=target)
$$;
