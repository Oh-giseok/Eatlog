"""Simulate attendance only for registered, unstaffed demo stores."""
from uuid import uuid4

from .store_reservation_writes import confirmed_reservation_customer


def due_demo_reservations(conn, limit):
    return conn.execute(
        """SELECT r.store_id,r.id FROM reservations r
           JOIN demo_reservation_stores d ON d.id=r.store_id
           WHERE is_demo_store(r.store_id) AND r.booked_by_account_id IS NOT NULL
             AND r.cancelled_at IS NULL AND r.no_show_assessed_at IS NULL
             AND r.scheduled_start<=statement_timestamp()
             AND (r.status IN ('confirmed','called') OR
                  (r.status='admitted' AND r.scheduled_end<=statement_timestamp()
                   AND EXISTS (SELECT FROM visits v WHERE v.reservation_id=r.id
                               AND v.status='arrived' AND v.entry_channel='demo_reservation')))
           ORDER BY r.scheduled_start,r.id LIMIT %s""", (limit,),
    ).fetchall()


def advance_demo(conn, store_id, reservation_id):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        r = conn.execute(
            """SELECT *,statement_timestamp() AS at FROM reservations
               WHERE store_id=%s AND id=%s AND is_demo_store(store_id)
                 AND booked_by_account_id IS NOT NULL AND cancelled_at IS NULL
                 AND no_show_assessed_at IS NULL AND scheduled_start<=statement_timestamp()
                 AND status IN ('confirmed','called','admitted') FOR UPDATE""",
            (store_id, reservation_id),
        ).fetchone()
        if not r:
            return
        if r["status"] != "admitted":
            customer, account = confirmed_reservation_customer(conn, r)
            visit = uuid4()
            conn.execute(
                """INSERT INTO visits(id,store_id,reservation_id,party_size,entry_channel,arrived_at,status)
                   VALUES (%s,%s,%s,%s,'demo_reservation',%s,'arrived')""",
                (visit, store_id, reservation_id, r["party_size"], r["scheduled_start"]),
            )
            conn.execute(
                """INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,
                       account_id_at_confirmation,confirmed_at)
                   VALUES (gen_random_uuid(),%s,%s,%s,'primary',%s,%s)""",
                (store_id, visit, customer, account, r["scheduled_start"]),
            )
            # Keep the bounded allocation. A live POS occupancy blocks even future slots.
            if conn.execute(
                """UPDATE seat_allocations SET visit_id=%s,occupied_at=%s
                   WHERE store_id=%s AND reservation_id=%s AND is_blocking AND visit_id IS NULL""",
                (visit, r["scheduled_start"], store_id, reservation_id),
            ).rowcount != 1:
                raise ValueError("Demo reservation requires one allocation")
            conn.execute("UPDATE reservations SET status='admitted' WHERE id=%s", (reservation_id,))
            conn.execute(
                """INSERT INTO reservation_events(id,reservation_id,event_type,from_status,to_status,occurred_at)
                   VALUES (gen_random_uuid(),%s,'reservation_admitted',%s,'admitted',%s)""",
                (reservation_id, r["status"], r["scheduled_start"]),
            )
            # Only pre-migration bookings can have a POS receipt.
            conn.execute("UPDATE pos_arrivals SET visit_id=%s WHERE store_id=%s AND reservation_id=%s",
                         (visit, store_id, reservation_id))
        if r["scheduled_end"] <= r["at"]:
            end = r["scheduled_end"]
            completed = conn.execute(
                """UPDATE visits SET status='completed',completed_at=%s
                   WHERE store_id=%s AND reservation_id=%s AND entry_channel='demo_reservation'
                     AND status='arrived' RETURNING id""", (end, store_id, reservation_id),
            ).fetchone()
            if completed:
                conn.execute(
                    """UPDATE seat_allocations SET status='released',is_blocking=false,released_at=%s
                       WHERE store_id=%s AND visit_id=%s AND is_blocking""",
                    (end, store_id, completed["id"]),
                )
                conn.execute(
                    """INSERT INTO visit_events(id,visit_id,event_type,from_status,to_status,occurred_at)
                       VALUES (gen_random_uuid(),%s,'visit_completed','arrived','completed',%s)""",
                    (completed["id"], end),
                )
