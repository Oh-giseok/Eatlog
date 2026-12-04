-- C08 / M04 / M05: remember the account confirmed for a real visit.
-- confirmed_by_account_id is the staff actor; it is not the customer's identity.
-- A later link of a store customer to an app account must not disclose visits
-- that were recorded before that link. New writes capture the account at the
-- time of admission. Old rows previously visible to their own confirming
-- account remain visible; staff-confirmed historical rows are not auto-linked.
ALTER TABLE visit_customers
    ADD COLUMN account_id_at_confirmation uuid REFERENCES accounts(id);

UPDATE visit_customers vc
SET account_id_at_confirmation = sc.current_account_id
FROM store_customers sc
WHERE sc.id = vc.store_customer_id
  AND sc.store_id = vc.store_id
  AND sc.current_account_id IS NOT NULL
  AND vc.confirmed_by_account_id = sc.current_account_id;

CREATE INDEX visit_customers_confirmed_account_idx
    ON visit_customers(account_id_at_confirmation, confirmed_at DESC)
    WHERE account_id_at_confirmation IS NOT NULL;
