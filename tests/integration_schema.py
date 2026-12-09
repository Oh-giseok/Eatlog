"""Run all migrations in a rolled-back PostgreSQL schema and exercise DB boundaries.

Set EATLOG_TEST_DATABASE_URL to a disposable local database. No tables persist.
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]


def rejected(conn, statement, params, sqlstate):
    conn.execute("SAVEPOINT expected_rejection")
    try:
        conn.execute(statement, params)
    except psycopg.Error as exc:
        conn.execute("ROLLBACK TO SAVEPOINT expected_rejection")
        assert exc.sqlstate == sqlstate, (exc.sqlstate, sqlstate)
    else:
        conn.execute("ROLLBACK TO SAVEPOINT expected_rejection")
        raise AssertionError(f"expected PostgreSQL {sqlstate}: {statement}")
    finally:
        conn.execute("RELEASE SAVEPOINT expected_rejection")


def main():
    dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
    if not dsn:
        raise SystemExit("EATLOG_TEST_DATABASE_URL is required")
    with psycopg.connect(dsn) as conn:
        schema = "eatlog_schema_test_" + uuid4().hex
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
        for migration in sorted((ROOT / "database" / "migrations").glob("[0-9]*.sql")):
            conn.execute(migration.read_text(encoding="utf-8"))

        store, other_store, policy, resource, floor_plan, reservation, account = (uuid4() for _ in range(7))
        first_waitlist = uuid4()
        start = datetime(2026, 12, 4, 9, tzinfo=UTC)
        end = start + timedelta(hours=1)
        for store_id in (store, other_store):
            conn.execute(
                "INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'Mock store','Mock address','Asia/Seoul','active')",
                (store_id,),
            )
        conn.execute(
            "INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,effective_from) "
            "VALUES (%s,%s,1,true,true,'unconfigured','table',%s)", (policy, store, start),
        )
        rejected(conn,
            "INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,effective_from) "
            "VALUES (%s,%s,2,true,true,'unconfigured','table',%s)",
            (uuid4(), store, start + timedelta(minutes=1)), "23P01")
        conn.execute(
            "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Mock customer')",
            (account,),
        )
        publication_insert = (
            "INSERT INTO store_publication_events(id,store_id,actor_account_id) VALUES (%s,%s,%s)"
        )
        conn.execute(publication_insert, (uuid4(), store, account))
        rejected(conn, publication_insert, (uuid4(), store, account), "23505")
        rejected(conn, publication_insert, (uuid4(), other_store, uuid4()), "23503")
        conn.execute(
            "INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,%s,1,2,'waiting',%s)", (first_waitlist, store, account, policy, start.date(), start),
        )
        rejected(conn,
            "INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,%s,2,2,'waiting',%s)",
            (uuid4(), store, account, policy, start.date(), start), "23505")
        conn.execute(
            "INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity) "
            "VALUES (%s,%s,'table','T1',1,4)", (resource, store),
        )
        conn.execute(
            "INSERT INTO floor_plan_versions(id,store_id,version,status,canvas_width,canvas_height) "
            "VALUES (%s,%s,1,'active',100,100)", (floor_plan, store),
        )
        conn.execute(
            "INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code) "
            "VALUES (%s,%s,%s,%s,0,0,10,10,0,'rectangle')",
            (uuid4(), store, floor_plan, resource),
        )
        other_resource = uuid4()
        conn.execute(
            "INSERT INTO seating_resources(id,store_id,resource_kind,label,min_capacity,max_capacity) "
            "VALUES (%s,%s,'table','Other-T1',1,4)", (other_resource, other_store),
        )
        rejected(conn,
            "INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code) "
            "VALUES (%s,%s,%s,%s,0,0,10,10,0,'rectangle')",
            (uuid4(), other_store, floor_plan, other_resource), "23503")
        rejected(conn,
            "INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status) "
            "VALUES (%s,%s,%s,2,%s,%s,'requested')",
            (uuid4(), other_store, policy, start, end), "23503")
        conn.execute(
            "INSERT INTO reservations(id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status) "
            "VALUES (%s,%s,%s,2,%s,%s,'requested')", (reservation, store, policy, start, end),
        )
        allocation = uuid4()
        conn.execute(
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'held')",
            (allocation, store, resource, floor_plan, reservation, start, end),
        )
        rejected(conn,
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'held')",
            (uuid4(), store, resource, floor_plan, reservation, start, end), "23P01")
        child_resource = uuid4()
        conn.execute(
            "INSERT INTO seating_resources(id,store_id,parent_resource_id,resource_kind,label,min_capacity,max_capacity) "
            "VALUES (%s,%s,%s,'seat','T1-S1',1,1)", (child_resource, store, resource),
        )
        conn.execute(
            "INSERT INTO floor_plan_placements(id,store_id,floor_plan_id,resource_id,x,y,width,height,rotation,shape_code) "
            "VALUES (%s,%s,%s,%s,20,0,10,10,0,'rectangle')",
            (uuid4(), store, floor_plan, child_resource),
        )
        rejected(conn,
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'held')",
            (uuid4(), store, child_resource, floor_plan, reservation, start, end), "23P01")
        conn.execute(
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'held')",
            (uuid4(), store, resource, floor_plan, reservation, end, end + timedelta(hours=1)),
        )
        rejected(conn,
            "INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason) "
            "VALUES (%s,%s,%s,%s,%s,'maintenance')",
            (uuid4(), store, resource, start, end), "23P01")

        # A called waitlist party has no reservation or visit yet, but blocks
        # the same table availability ledger used by customer reservations.
        call_start = end + timedelta(hours=1)
        call_end = call_start + timedelta(hours=1)
        conn.execute("UPDATE waitlist_entries SET status='called', called_at=%s WHERE id=%s",
                     (call_start, first_waitlist))
        called_allocation = uuid4()
        conn.execute(
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'called_hold')",
            (called_allocation, store, resource, floor_plan, first_waitlist, call_start, call_end),
        )
        rejected(conn,
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'called_hold')",
            (uuid4(), store, resource, floor_plan, first_waitlist, call_end, call_end + timedelta(hours=1)), "23505")
        rejected(conn,
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,reservation_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'held')",
            (uuid4(), store, resource, floor_plan, reservation, call_start, call_end), "23P01")

        other_waitlist = uuid4()
        conn.execute(
            "INSERT INTO waitlist_entries(id,store_id,policy_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,2,2,'called',%s)",
            (other_waitlist, store, policy, start.date(), call_start),
        )
        other_visit = uuid4()
        conn.execute(
            "INSERT INTO visits(id,store_id,waitlist_entry_id,party_size,entry_channel,arrived_at,status) "
            "VALUES (%s,%s,%s,2,'waitlist',%s,'arrived')", (other_visit, store, other_waitlist, call_start),
        )
        rejected(conn, "UPDATE seat_allocations SET visit_id=%s WHERE id=%s",
                 (other_visit, called_allocation), "23514")
        called_visit = uuid4()
        conn.execute(
            "INSERT INTO visits(id,store_id,waitlist_entry_id,party_size,entry_channel,arrived_at,status) "
            "VALUES (%s,%s,%s,2,'waitlist',%s,'arrived')", (called_visit, store, first_waitlist, call_start),
        )
        conn.execute("UPDATE seat_allocations SET visit_id=%s, occupied_at=%s, status='occupied' WHERE id=%s",
                     (called_visit, call_start, called_allocation))
        conn.execute("UPDATE seat_allocations SET is_blocking=false, released_at=%s, status='released' WHERE id=%s",
                     (call_start + timedelta(minutes=30), called_allocation))
        assert conn.execute("SELECT count(*) FROM seat_allocations WHERE waitlist_entry_id=%s AND is_blocking",
                            (first_waitlist,)).fetchone()[0] == 0

        # A new waitlist request can point to an old app reservation without
        # changing the old reservation or silently moving its queue position.
        late_reservation, different_account = uuid4(), uuid4()
        conn.execute(
            "INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Another')",
            (different_account,),
        )
        conn.execute(
            "INSERT INTO reservations(id,store_id,booked_by_account_id,policy_id,party_size,scheduled_start,scheduled_end,status) "
            "VALUES (%s,%s,%s,%s,2,%s,%s,'grace_expired')",
            (late_reservation, store, account, policy, start, end),
        )
        conn.execute("UPDATE waitlist_entries SET status='call_expired', is_active=false WHERE id=%s",
                     (first_waitlist,))
        conn.execute(
            "INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,origin_reservation_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,3,2,'waiting',%s)",
            (uuid4(), store, account, policy, late_reservation, start.date(), call_end),
        )
        rejected(conn,
            "INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,origin_reservation_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,4,2,'waiting',%s)",
            (uuid4(), store, different_account, policy, late_reservation, start.date(), call_end), "23503")
        rejected(conn,
            "INSERT INTO waitlist_entries(id,store_id,policy_id,origin_reservation_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,%s,5,2,'waiting',%s)",
            (uuid4(), store, policy, late_reservation, start.date(), call_end), "23514")

        other_policy, foreign_waitlist = uuid4(), uuid4()
        conn.execute(
            "INSERT INTO operating_policies(id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,effective_from) "
            "VALUES (%s,%s,1,true,true,'unconfigured','table',%s)",
            (other_policy, other_store, start),
        )
        conn.execute(
            "INSERT INTO waitlist_entries(id,store_id,policy_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,1,2,'called',%s)",
            (foreign_waitlist, other_store, other_policy, start.date(), call_start),
        )
        rejected(conn,
            "INSERT INTO seat_allocations(id,store_id,resource_id,floor_plan_id,waitlist_entry_id,starts_at,ends_at,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'called_hold')",
            (uuid4(), store, resource, floor_plan, foreign_waitlist,
             call_end + timedelta(hours=1), call_end + timedelta(hours=2)), "23503")
        rejected(conn,
            "INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,origin_reservation_id,service_date,queue_number,party_size,status,registered_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,2,2,'waiting',%s)",
            (uuid4(), other_store, account, other_policy, late_reservation, start.date(), call_end), "23503")

        visit = uuid4()
        conn.execute(
            "INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) "
            "VALUES (%s,%s,2,'walk_in',%s,'arrived')", (visit, store, start),
        )
        assert conn.execute("SELECT count(*) FROM visit_customers WHERE visit_id=%s", (visit,)).fetchone()[0] == 0
        conn.execute("UPDATE visits SET source_key='walk-in-one' WHERE id=%s", (visit,))
        rejected(conn,
            "INSERT INTO visits(id,store_id,party_size,entry_channel,source_key,arrived_at,status) "
            "VALUES (%s,%s,2,'walk_in','walk-in-one',%s,'arrived')",
            (uuid4(), store, start), "23505")
        order = uuid4()
        rejected(conn,
            "INSERT INTO sales_orders(id,store_id,visit_id,origin,source_key,ordered_at,status,currency,gross_amount,discount_amount,net_amount) "
            "VALUES (%s,%s,%s,'manual_pos','sale-1',%s,'paid','KRW',10000,0,10000)",
            (uuid4(), other_store, visit, start), "23503")
        conn.execute(
            "INSERT INTO sales_orders(id,store_id,visit_id,origin,source_key,ordered_at,status,currency,gross_amount,discount_amount,net_amount) "
            "VALUES (%s,%s,%s,'manual_pos','sale-1',%s,'paid','KRW',10000,0,10000)",
            (order, store, visit, start),
        )
        rejected(conn,
            "INSERT INTO sales_orders(id,store_id,visit_id,origin,source_key,ordered_at,status,currency,gross_amount,discount_amount,net_amount) "
            "VALUES (%s,%s,%s,'manual_pos','sale-1',%s,'paid','KRW',10000,0,10000)",
            (uuid4(), store, visit, start), "23505")

        # A confirmed reservation visitor can be linked to only one primary
        # customer. The existing composite FKs reject a customer from another store.
        reservation_visit = uuid4()
        conn.execute(
            "INSERT INTO visits(id,store_id,reservation_id,party_size,entry_channel,arrived_at,status) "
            "VALUES (%s,%s,%s,2,'reservation',%s,'arrived')",
            (reservation_visit, store, late_reservation, start),
        )
        customer, companion, foreign_customer = uuid4(), uuid4(), uuid4()
        for customer_id, customer_store in ((customer, store), (companion, store),
                                            (foreign_customer, other_store)):
            conn.execute(
                "INSERT INTO store_customers(id,store_id,status) VALUES (%s,%s,'active')",
                (customer_id, customer_store),
            )
        reservation_participant = uuid4()
        conn.execute(
            "INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at) "
            "VALUES (%s,%s,%s,%s,'primary',%s)",
            (reservation_participant, store, reservation_visit, customer, start),
        )
        rejected(conn,
            "INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at) "
            "VALUES (%s,%s,%s,%s,'primary',%s)",
            (uuid4(), store, reservation_visit, companion, start), "23505")
        rejected(conn,
            "INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at) "
            "VALUES (%s,%s,%s,%s,'companion',%s)",
            (uuid4(), store, reservation_visit, foreign_customer, start), "23503")

        participant, second_participant, other_participant = uuid4(), uuid4(), uuid4()
        for participant_id, participant_visit, customer_id, role in (
            (participant, visit, customer, 'primary'),
            (second_participant, visit, companion, 'companion'),
            (other_participant, other_visit, companion, 'primary'),
        ):
            conn.execute(
                "INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (participant_id, store, participant_visit, customer_id, role, start),
            )
        payment, split_payment, anonymous_payment = uuid4(), uuid4(), uuid4()
        for payment_id, amount in ((payment, 4000), (split_payment, 4000),
                                   (anonymous_payment, 2000)):
            conn.execute(
                "INSERT INTO payments(id,store_id,order_id,amount,currency,method_code,status,paid_at) "
                "VALUES (%s,%s,%s,%s,'KRW','cash','paid',%s)",
                (payment_id, store, order, amount, start),
            )
        attribution_insert = (
            "INSERT INTO payment_customer_attributions"
            "(payment_id,order_id,store_id,visit_id,visit_customer_id,confirmed_by_account_id,confirmed_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)"
        )
        conn.execute(attribution_insert, (payment, order, store, visit, participant, account, start))
        conn.execute(attribution_insert, (split_payment, order, store, visit, second_participant, account, start))
        rejected(conn, attribution_insert,
                 (payment, order, store, visit, second_participant, account, start), "23505")
        rejected(conn, attribution_insert,
                 (anonymous_payment, order, other_store, visit, participant, account, start), "23503")
        rejected(conn, attribution_insert,
                 (anonymous_payment, order, store, other_visit, other_participant, account, start), "23503")
        rejected(conn, attribution_insert,
                 (anonymous_payment, order, store, visit, other_participant, account, start), "23503")
        assert conn.execute(
            "SELECT count(*) FROM payment_customer_attributions WHERE order_id=%s", (order,),
        ).fetchone()[0] == 2
        # A hard-deleted menu leaves the immutable order name/price and replay ID.
        menu_id, line_id = uuid4(), uuid4()
        conn.execute(
            "INSERT INTO menu_items(id,store_id,name,current_price,currency) "
            "VALUES (%s,%s,'Recorded menu',10000,'KRW')", (menu_id, store),
        )
        conn.execute(
            """INSERT INTO sales_order_items
               (id,store_id,visit_id,order_id,menu_item_id,name_snapshot,quantity,
                unit_price,discount_amount,line_amount,status)
               VALUES (%s,%s,%s,%s,%s,'Recorded menu',1,10000,0,10000,'ordered')""",
            (line_id, store, visit, order, menu_id),
        )
        assert conn.execute(
            "SELECT menu_item_id_snapshot FROM sales_order_items WHERE id=%s", (line_id,),
        ).fetchone()[0] == menu_id
        conn.execute("UPDATE sales_order_items SET menu_item_id=NULL WHERE id=%s", (line_id,))
        conn.execute("DELETE FROM menu_items WHERE id=%s", (menu_id,))
        assert conn.execute(
            "SELECT menu_item_id,menu_item_id_snapshot,name_snapshot,unit_price "
            "FROM sales_order_items WHERE id=%s", (line_id,),
        ).fetchone() == (None, menu_id, "Recorded menu", 10000)
        conn.rollback()

        # Upgrade an existing 0009 schema with saved visit, order and payment
        # rows. 0010 must not require the existing POS API to change its INSERT.
        upgrade_schema = "eatlog_upgrade_test_" + uuid4().hex
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(upgrade_schema)))
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(upgrade_schema)))
        migrations = sorted((ROOT / "database" / "migrations").glob("[0-9]*.sql"))
        for migration in migrations:
            if migration.name >= "0010_":
                continue
            conn.execute(migration.read_text(encoding="utf-8"))
        old_store, old_account, old_customer, old_visit, old_participant, old_order, old_payment = (
            uuid4() for _ in range(7)
        )
        conn.execute(
            "INSERT INTO stores(id,name,address,timezone,status) "
            "VALUES (%s,'Existing store','Mock address','Asia/Seoul','active')", (old_store,),
        )
        conn.execute(
            "INSERT INTO accounts(id,status,preferred_mode,display_name) "
            "VALUES (%s,'active','customer','Existing customer')", (old_account,),
        )
        conn.execute(
            "INSERT INTO store_customers(id,store_id,current_account_id,status) "
            "VALUES (%s,%s,%s,'active')", (old_customer, old_store, old_account),
        )
        conn.execute(
            "INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) "
            "VALUES (%s,%s,1,'walk_in',%s,'arrived')", (old_visit, old_store, start),
        )
        conn.execute(
            "INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_by_account_id,confirmed_at) "
            "VALUES (%s,%s,%s,%s,'primary',%s,%s)",
            (old_participant, old_store, old_visit, old_customer, old_account, start),
        )
        conn.execute(
            "INSERT INTO sales_orders(id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount) "
            "VALUES (%s,%s,%s,'virtual_pos',%s,'paid','KRW',10000,0,10000)",
            (old_order, old_store, old_visit, start),
        )
        old_menu, old_line = uuid4(), uuid4()
        conn.execute(
            "INSERT INTO menu_items(id,store_id,name,current_price,currency) "
            "VALUES (%s,%s,'Old menu',10000,'KRW')", (old_menu, old_store),
        )
        conn.execute(
            """INSERT INTO sales_order_items
               (id,store_id,visit_id,order_id,menu_item_id,name_snapshot,quantity,
                unit_price,discount_amount,line_amount,status)
               VALUES (%s,%s,%s,%s,%s,'Old menu',1,10000,0,10000,'ordered')""",
            (old_line, old_store, old_visit, old_order, old_menu),
        )
        conn.execute(
            "INSERT INTO payments(id,store_id,order_id,amount,currency,method_code,status,paid_at) "
            "VALUES (%s,%s,%s,10000,'KRW','cash','paid',%s)",
            (old_payment, old_store, old_order, start),
        )
        for migration in migrations:
            if migration.name >= "0010_":
                conn.execute(migration.read_text(encoding="utf-8"))
        assert conn.execute("SELECT count(*) FROM payments WHERE id=%s", (old_payment,)).fetchone()[0] == 1
        assert conn.execute(
            "SELECT menu_item_id_snapshot FROM sales_order_items WHERE id=%s", (old_line,),
        ).fetchone()[0] == old_menu
        conn.execute("UPDATE sales_order_items SET menu_item_id=NULL WHERE id=%s", (old_line,))
        conn.execute("DELETE FROM menu_items WHERE id=%s", (old_menu,))
        assert conn.execute(
            "SELECT menu_item_id_snapshot,name_snapshot,unit_price FROM sales_order_items WHERE id=%s",
            (old_line,),
        ).fetchone() == (old_menu, "Old menu", 10000)
        assert conn.execute("SELECT count(*) FROM visit_customers WHERE id=%s", (old_participant,)).fetchone()[0] == 1
        assert conn.execute(
            "SELECT account_id_at_confirmation FROM visit_customers WHERE id=%s", (old_participant,),
        ).fetchone()[0] == old_account
        assert conn.execute("SELECT count(*) FROM payment_customer_attributions").fetchone()[0] == 0
        conn.execute(
            "INSERT INTO payment_customer_attributions"
            "(payment_id,order_id,store_id,visit_id,visit_customer_id,confirmed_by_account_id,confirmed_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (old_payment, old_order, old_store, old_visit, old_participant, old_account, start),
        )
        event_insert = (
            "INSERT INTO sales_order_events"
            "(id,store_id,order_id,actor_account_id,event_type,source_key,"
            "request_fingerprint,before_snapshot,after_snapshot,occurred_at) "
            "VALUES (%s,%s,%s,%s,'order_edited','audit-once','{}'::jsonb,'{}'::jsonb,'{}'::jsonb,%s)"
        )
        conn.execute(event_insert, (uuid4(), old_store, old_order, old_account, start))
        rejected(conn, event_insert, (uuid4(), old_store, old_order, old_account, start), "23505")
        conn.rollback()
    print("fresh 0001-0024 schema and existing 0009-to-0024 upgrade passed; publication, policy, menu, complaint, review, AI, notification and membership schema validated")


if __name__ == "__main__":
    main()
