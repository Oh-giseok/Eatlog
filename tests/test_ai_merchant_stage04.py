"""Stage 04 merchant READ checks against a rollback-only isolated *_test DB."""

import os
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi import HTTPException
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from eatlog_api.domains.ai import agent, harness, read_views, tools
from eatlog_api.domains.ai.privacy import ModelBoundary
from eatlog_api.domains.ai.merchant import customer_analysis, extra_reads, report_reads


class MerchantStage04Reads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not dsn:
            raise unittest.SkipTest("EATLOG_TEST_DATABASE_URL required")
        info = conninfo_to_dict(dsn)
        if info.get("host") not in {"localhost", "127.0.0.1", "::1"} or not info.get("dbname", "").endswith("_test"):
            raise RuntimeError("Fixture writes require a loopback *_test database")
        cls.dsn = dsn
        with psycopg.connect(dsn) as conn:
            migrations = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
            if "0020_ai_execution_audit.sql" not in migrations:
                raise RuntimeError("Stage 04 requires migration 0020")

    def setUp(self):
        self.conn = psycopg.connect(self.dsn, row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.store, self.other_store, self.owner, self.denied, self.policy = (uuid4() for _ in range(5))
        self.day = date(2026, 12, 1)
        self.at = datetime(2026, 12, 1, 3, tzinfo=timezone.utc)  # 12:00 Asia/Seoul
        for store in (self.store, self.other_store):
            self.conn.execute("INSERT INTO stores(id,name,address,timezone,status,is_published) VALUES (%s,'Synthetic AI4','Test','Asia/Seoul','active',true)", (store,))
        for account in (self.owner, self.denied):
            self.conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','store','Synthetic')", (account,))
        self.conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,permissions,status) VALUES (%s,%s,%s,'owner','{}','active')", (uuid4(), self.store, self.owner))
        self.conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,permissions,status) VALUES (%s,%s,%s,'staff','{}','active')", (uuid4(), self.store, self.denied))
        self.conn.execute("""INSERT INTO operating_policies
            (id,store_id,version,reservation_enabled,waitlist_enabled,confirmation_mode,booking_unit,effective_from)
            VALUES (%s,%s,1,true,true,'instant','table',%s)""", (self.policy, self.store, self.at - timedelta(days=1)))
        @contextmanager
        def connection():
            yield self.conn
        self.patcher = patch.object(report_reads.auth, "connection", side_effect=connection)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_registered_period_and_cancelled_visits(self):
        ids = [uuid4() for _ in range(3)]
        key = uuid4().hex
        for i, uid in enumerate(ids):
            self.conn.execute("""INSERT INTO store_customers
                (id,store_id,display_name,status,phone_verified_at,phone_cipher)
                VALUES (%s,%s,'Synthetic','active',now(),pgp_sym_encrypt(%s,%s)::text)""",
                (uid,self.store,f"0100000123{i}",key))
            if i < 2:
                self.conn.execute("""INSERT INTO store_memberships
                    (id,store_id,store_customer_id,phone_lookup_hash,registered_by_account_id)
                    VALUES (%s,%s,%s,%s,%s)""",(uuid4(),self.store,uid,uuid4().hex*2,self.owner))
        with patch.dict(os.environ,EATLOG_PERSON_KEY_SECRET=key):
            from eatlog_api.domains.ai import sessions
            roster = dict(kind="store_customers", data=[dict(customer_ref=str(uid)) for uid in ids])
            detail = dict(kind="store_customer",data=dict(customer_ref=str(ids[0])))
            candidates = dict(kind="store_customer_name_candidates",candidates=[dict(customer_ref=str(ids[1]))])
            message = dict(read_views=[roster,detail,candidates])
            sessions._crm_display(self.conn,self.owner,dict(mode="merchant",store_id=self.store),[message])
            visible, single, found = message["read_views"]
            self.assertEqual([row.get("display_phone") for row in visible["data"]],["01000001230","01000001231",None])
            self.assertEqual(single["data"]["display_phone"],"01000001230")
            self.assertEqual(found["candidates"][0]["display_phone"],"01000001231")
            self.assertNotIn("0100000",repr([roster,detail,candidates]))
            self.assertNotIn("0100000",repr(ModelBoundary().minimize(visible)))
            self.assertNotIn("display_labels",roster)
            self.waitlist("waiting",1)
            self.conn.execute("UPDATE waitlist_entries SET store_customer_id=%s WHERE store_id=%s",(ids[0],self.store))
            entry=self.conn.execute("SELECT id FROM waitlist_entries WHERE store_id=%s",(self.store,)).fetchone()["id"]
            queue=dict(kind="store_active_waitlist",entries=[dict(entry_id=str(entry))])
            page=dict(read_views=[queue])
            extra_reads.display_phones(self.conn,self.owner,self.store,[page])
            self.assertEqual(page["read_views"][0]["entries"][0]["display_phone"],"01000001230")
            self.assertNotIn("display_phone",repr(queue))
            with self.assertRaises(HTTPException):
                extra_reads.display_phones(self.conn,self.denied,self.store,[dict(read_views=[queue])])
        for i, uid in enumerate([*ids,None,ids[0],ids[1]]):
            vid = uuid4()
            at = self.at + timedelta(minutes=i,days=int(i==5))
            self.conn.execute("""INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                VALUES (%s,%s,1,'walk_in',%s,%s)""",(vid,self.store,at,"cancelled" if i==4 else "completed"))
            if uid:
                self.conn.execute("""INSERT INTO visit_customers
                    (id,store_id,visit_id,store_customer_id,party_role,confirmed_at)
                    VALUES (%s,%s,%s,%s,'primary',%s)""",(uuid4(),self.store,vid,uid,at))
        period = dict(start_date=self.day.isoformat(),end_date=self.day.isoformat())
        aggregate = harness.dispatch("store_repeat_visits",period,self.owner,"merchant",self.store)
        self.assertEqual((aggregate["identified_customers"],aggregate["returning_customers"],
                          aggregate["return_rate_pct"],aggregate["cancelled_count"]),(2,1,50,1))
        def read(uid):
            return harness.dispatch("store_customer_visit_analysis",dict(period,record_id=str(uid)),
                                    self.owner,"merchant",self.store)
        result = read(ids[0])
        self.assertEqual((result["visit_count"],result["attended_count"],result["cancelled_count"]),(2,1,1))
        self.assertEqual(result["weekday_names"],["화요일"])
        self.assertEqual(read(ids[1])["visit_count"],1)
        with self.assertRaises(HTTPException) as error:
            read(ids[2])
        self.assertEqual(error.exception.status_code,404)

    def test_unavailable_search_preserves_advice(self):
        from eatlog_api.domains.ai import external_search
        for duration in ("7일", "일주일"):
            advice = f"{duration} 동안 고객 반응을 관찰하세요."
            answer = external_search.unavailable_answer({"cause":"timeout"},
                f"원가와 고객 반응을 먼저 점검하는 것이 좋습니다. {advice} 외식 물가가 5% 상승했습니다.",False)
            self.assertIn(advice,answer)
            self.assertNotIn("5%",answer)

    def reservation(self, status, offset=0, name=None):
        record = uuid4()
        self.conn.execute("""INSERT INTO reservations
            (id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status,contact_name_snapshot)
            VALUES (%s,%s,%s,2,%s,%s,%s,%s)""",
            (record, self.store, self.policy, self.at + timedelta(hours=offset),
             self.at + timedelta(hours=offset + 1), status, name))
        return record

    def waitlist(self, status, number, admitted=False, name=None):
        record = uuid4()
        registered = self.at - timedelta(minutes=30)
        admitted_at = self.at if admitted else None
        self.conn.execute("""INSERT INTO waitlist_entries
            (id,store_id,policy_id,service_date,queue_number,party_size,status,registered_at,admitted_at,contact_snapshot)
            VALUES (%s,%s,%s,%s,%s,2,%s,%s,%s,%s)""",
            (record, self.store, self.policy, self.day, number, status, registered, admitted_at, name))
        if admitted:
            self.conn.execute("""INSERT INTO waitlist_events
                (id,waitlist_entry_id,event_type,to_status,occurred_at) VALUES
                (%s,%s,'waitlist_called','called',%s),(%s,%s,'waitlist_recalled','called',%s)""",
                (uuid4(), record, registered + timedelta(minutes=5),
                 uuid4(), record, registered + timedelta(minutes=20)))
        return record

    def test_stage042_field_name_search_is_record_scoped_and_card_only(self):
        first = self.waitlist("admitted", 1, name="홍 지수")
        second = self.waitlist("waiting", 2, name="홍지수")
        self.reservation("confirmed", name="홍지수")
        result = extra_reads.field_customer_candidates(self.owner, self.store, "홍지수")
        self.assertEqual(len(result["candidates"]), 3)
        self.assertEqual(result["total"], 3)
        self.assertNotIn("홍지수", repr(result))
        self.assertTrue(result["ambiguous"])
        view = read_views.project("store_field_customer_candidates", result)
        self.assertEqual(view["total"], 3)
        card = read_views.attach_customer_labels(view, self.owner, self.store)
        self.assertEqual(card["display_labels"][str(first)], "홍 지수")
        self.assertEqual(card["display_labels"][str(second)], "홍지수")
        self.assertNotIn("display_labels", ModelBoundary().minimize(card))
        linked = uuid4()
        self.conn.execute("INSERT INTO store_customers(id,store_id,display_name,status) VALUES (%s,%s,'현장 별명','active')", (linked, self.store))
        self.conn.execute("UPDATE waitlist_entries SET store_customer_id=%s WHERE id=%s", (linked, first))
        matched_snapshot = extra_reads.field_customer_candidates(self.owner, self.store, "홍지수")
        self.assertIn(str(first), [item["record_id"] for item in matched_snapshot["candidates"]])
        with self.assertRaises(HTTPException):
            extra_reads.field_customer_candidates(self.denied, self.store, "홍지수")
        for number in range(10, 31):
            self.waitlist("waiting", number, name="홍지수")
        capped = extra_reads.field_customer_candidates(self.owner, self.store, "홍지수")
        self.assertEqual(capped["total"], 24)
        self.assertEqual(len(capped["candidates"]), 20)
        self.assertTrue(capped["more_results"])
        final_page = extra_reads.field_customer_candidates(self.owner, self.store, "홍지수", 20)
        self.assertEqual((final_page["total"], len(final_page["candidates"])), (24, 4))
        self.assertFalse(final_page["more_results"])
        self.assertFalse({item["record_id"] for item in capped["candidates"]}
                         & {item["record_id"] for item in final_page["candidates"]})

    def test_stage042_active_waitlist_has_full_count_and_no_call_execution(self):
        from eatlog_api.domains.ai.merchant import waitlist_reads
        self.waitlist("waiting", 1, name="홍지수")
        self.waitlist("called", 2, name="홍지수")
        self.waitlist("admitted", 3, name="홍지수")
        result = waitlist_reads.active_waitlist(self.owner, self.store)
        self.assertEqual(result["total_active"], 2)
        self.assertFalse(result["call_execution_available"])
        self.assertEqual(len(result["entries"]), 2)
        self.assertEqual(result["entries"][0]["customer_label"], "홍지수")
        self.assertNotIn("customer_label", repr(ModelBoundary().minimize(result)))
        with self.assertRaises(HTTPException):
            waitlist_reads.active_waitlist(self.denied, self.store)

    def test_stage044_waiting_pages_keep_total_order_and_status_counts(self):
        from eatlog_api.domains.ai.merchant import waitlist_reads
        for number in range(1, 25):
            self.waitlist("waiting" if number <= 20 else "called", number, name=f"현장{number}")
        first = waitlist_reads.active_waitlist(self.owner, self.store, 0)
        second = waitlist_reads.active_waitlist(self.owner, self.store, 20)
        self.assertEqual((first["total_active"], first["waiting_teams"], first["called_teams"]), (24, 20, 4))
        for page in (first, second):
            self.assertEqual((page["waiting_people"], page["called_people"]), (40, 8))
        self.assertEqual((len(first["entries"]), len(second["entries"])), (20, 4))
        self.assertTrue(first["more_results"])
        self.assertFalse(second["more_results"])
        self.assertEqual([entry["queue_number"] for entry in first["entries"] + second["entries"]], list(range(1, 25)))
        self.assertEqual(len({entry["entry_id"] for entry in first["entries"] + second["entries"]}), 24)
        self.assertFalse(second["call_execution_available"])
        for status, size in (("waiting", 20), ("called", 4)):
            page = read_views.project("store_active_waitlist", waitlist_reads.active_waitlist(
                self.owner, self.store, status=status))
            self.assertEqual((page["queue_status"], page["total"], page["total_active"]), (status, size, 24))
            self.assertEqual(len(page["entries"]), size)
            self.assertFalse(page["more_results"])
            self.assertTrue(all(row["status"] == status for row in page["entries"]))
        self.assertEqual(read_views.project("store_active_waitlist", second)["offset"], 20)

    def test_stage044_waiting_page_cardinality_boundaries(self):
        from eatlog_api.domains.ai.merchant import waitlist_reads
        inserted = 0
        for target in (0, 1, 5, 6, 10, 20, 21, 24):
            while inserted < target:
                inserted += 1
                self.waitlist("waiting", inserted, name=f"가상{inserted}")
            first = waitlist_reads.active_waitlist(self.owner, self.store)
            self.assertEqual(first["total_active"], target)
            self.assertEqual(len(first["entries"]), min(20, target))
            self.assertEqual(first["more_results"], target > 20)
            if target > 20:
                tail = waitlist_reads.active_waitlist(self.owner, self.store, 20)
                self.assertEqual(len(tail["entries"]), target - 20)
                self.assertEqual(first["entries"][-1]["queue_number"] + 1,
                                 tail["entries"][0]["queue_number"])

    def test_stage044_current_visits_paging_and_permission(self):
        for number in range(21):
            self.conn.execute("""INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status)
                VALUES (%s,%s,2,'walk_in',%s,'arrived')""",
                (uuid4(), self.store, self.at + timedelta(minutes=number)))
        first = report_reads.current_visits(self.owner, self.store, 0)
        tail = report_reads.current_visits(self.owner, self.store, 20)
        self.assertEqual((first["visit_count"], len(first["visits"]), first["more_results"]), (21, 20, True))
        self.assertEqual((tail["visit_count"], len(tail["visits"]), tail["more_results"]), (21, 1, False))
        self.assertFalse({row["visit_id"] for row in first["visits"]} & {row["visit_id"] for row in tail["visits"]})
        with self.assertRaises(HTTPException):
            report_reads.current_visits(self.denied, self.store, 20)

    def test_stage044_read_page_rechecks_session_owner_and_store_role(self):
        from fastapi import Response
        from eatlog_api.domains.ai import sessions
        session_id = uuid4()
        self.conn.execute("INSERT INTO ai_sessions(id,account_id,request_key,mode,store_id) VALUES (%s,%s,%s,'merchant',%s)",
                          (session_id, self.owner, uuid4(), self.store))
        self.waitlist("waiting", 1, name="홍지수")
        page = sessions.read_page(session_id, {"id": self.owner}, Response(),
                                  sessions.ReadPageRequest(kind="store_active_waitlist", offset=0))
        self.assertEqual(page["total_active"], 1)
        self.assertEqual(page["entries"][0]["queue_number"], 1)
        with self.assertRaises(HTTPException) as denied:
            sessions.read_page(session_id, {"id": self.denied}, Response(),
                               sessions.ReadPageRequest(kind="store_active_waitlist", offset=0))
        self.assertEqual(denied.exception.status_code, 404)
        with self.assertRaises(HTTPException) as missing_name:
            sessions.read_page(session_id, {"id": self.owner}, Response(),
                               sessions.ReadPageRequest(kind="store_field_customer_candidates", offset=0))
        self.assertEqual(missing_name.exception.status_code, 422)

    def test_stage042_today_reservation_names_are_ui_only(self):
        from eatlog_api.domains.ai.merchant import reservation_reads
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        local_midday = now.replace(hour=12, minute=0, second=0, microsecond=0)
        self.conn.execute("""INSERT INTO reservations
            (id,store_id,policy_id,party_size,scheduled_start,scheduled_end,status,contact_name_snapshot)
            VALUES (%s,%s,%s,2,%s,%s,'confirmed','현장 손님')""",
            (uuid4(), self.store, self.policy, local_midday, local_midday + timedelta(hours=1)))
        result = reservation_reads.today_reservation_people(self.owner, self.store, "not_admitted")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["reservations"][0]["customer_label"], "현장 손님")
        self.conn.execute("UPDATE reservations SET contact_phone_snapshot='01000001234' WHERE store_id=%s",(self.store,))
        page=dict(read_views=[dict(kind="store_today_reservation_people",reservations=result["reservations"])])
        extra_reads.display_phones(self.conn,self.owner,self.store,[page])
        self.assertEqual(page["read_views"][0]["reservations"][0]["display_phone"],"01000001234")
        self.assertNotIn("display_phone",repr(result))
        self.assertNotIn("customer_label", repr(ModelBoundary().minimize(result)))
        with self.assertRaises(HTTPException):
            reservation_reads.today_reservation_people(self.denied, self.store, "all")

    def test_stage042_current_visitors_require_all_identity_permissions(self):
        visit = uuid4()
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')", (visit, self.store, self.at))
        result = report_reads.current_visitor_people(self.owner, self.store)
        self.assertEqual(result["visit_count"], 1)
        self.assertEqual(result["visits"][0]["customer_labels"], ["익명 고객"])
        self.assertNotIn("customer_labels", repr(ModelBoundary().minimize(result)))
        with self.assertRaises(HTTPException):
            report_reads.current_visitor_people(self.denied, self.store)

    def test_full_counts_timing_and_local_period(self):
        self.reservation("confirmed")
        self.reservation("cancelled")
        self.reservation("no_show")
        self.waitlist("admitted", 1, admitted=True)
        self.waitlist("cancelled", 2)
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')", (uuid4(), self.store, self.at))
        result = report_reads.operations_report(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual((result["reservation_total"], result["waitlist_total"], result["visit_count"]), (3, 2, 1))
        self.assertEqual((result["cancellation_percent"], result["no_show_percent"]), (33.3, 33.3))
        self.assertEqual((result["admitted_sample"], result["average_wait_minutes"]), (1, 30))
        self.assertEqual((result["call_sample"], result["average_call_to_admit_minutes"]), (1, 10))
        self.assertEqual(result["hourly_arrivals"][0]["hour"], 12)
        self.assertEqual(result["period"]["timezone"], "Asia/Seoul")
        self.assertEqual(read_views.project("store_operations_report", result)["reservation_total"], 3)

    def test_empty_period_and_invalid_range(self):
        result = report_reads.operations_report(self.owner, self.store, 7, self.day, self.day)
        self.assertIsNone(result["cancellation_percent"])
        self.assertIsNone(result["average_wait_minutes"])
        with self.assertRaises(HTTPException):
            report_reads.operations_report(self.owner, self.store, 7, self.day + timedelta(days=1), self.day)

    def test_store_timezone_midnight_excludes_adjacent_day(self):
        self.conn.execute("UPDATE stores SET timezone='America/Los_Angeles' WHERE id=%s", (self.store,))
        for minute in (-1, 1):
            self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')",
                              (uuid4(), self.store, datetime(2026, 12, 1, 8, tzinfo=timezone.utc) + timedelta(minutes=minute)))
        result = report_reads.operations_report(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(result["visit_count"], 1)
        self.assertEqual(result["period"]["timezone"], "America/Los_Angeles")

    def test_status_list_is_bounded_separately_from_aggregate(self):
        for _ in range(23):
            self.reservation("confirmed")
        listing = report_reads.booking_status_list(self.owner, self.store, "reservation", "confirmed", 7, self.day, self.day)
        report = report_reads.operations_report(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(len(listing["records"]), 20)
        self.assertTrue(listing["more_results"])
        self.assertEqual(report["reservation_total"], 23)

    def test_homonyms_have_opaque_candidates(self):
        self.reservation("confirmed", name="홍 지수")
        self.reservation("confirmed", offset=1, name="홍지수")
        result = extra_reads.booking_name_candidates(self.owner, self.store, "reservation", "홍지수")
        self.assertTrue(result["ambiguous"])
        self.assertEqual(len(result["candidates"]), 2)
        self.assertNotIn("홍지수", repr(result["candidates"]))
        self.assertNotIn("contact_name_snapshot", repr(result))

    def test_crm_display_only_on_authorized_visible_cards(self):
        from eatlog_api.domains.ai import sessions, presentation
        own, foreign = uuid4(), uuid4()
        for ref, store in [(own, self.store), (foreign, self.other_store)]:
            self.conn.execute("INSERT INTO store_customers(id,store_id,display_name,status) VALUES (%s,%s,'가상고객','active')", (ref, store))
        session = {"mode": "merchant", "store_id": self.store}
        data = [{"customer_ref": str(ref)} for ref in (own, foreign)]
        raw = {"read_views": [{"kind": "store_customers", "data": data},
                              {"kind": "store_customer", "data": data[1]}]}
        visible = presentation.visible(raw)
        sessions._crm_display(self.conn, self.owner, session, [visible])
        roster, detail = visible["read_views"]
        self.assertEqual(roster["display_labels"], {str(own): "가상고객"})
        self.assertEqual(detail["display_labels"], {})
        self.assertNotIn("display_labels", repr(raw))
        with self.assertRaises(HTTPException):
            sessions._crm_display(self.conn, self.denied, session, [presentation.visible(raw)])
        self.conn.execute("UPDATE store_customers SET display_name='새등록명' WHERE id=%s", (own,))
        restored = presentation.visible(raw)
        sessions._crm_display(self.conn, self.owner, session, [restored])
        self.assertEqual(restored["read_views"][0]["display_labels"][str(own)], "새등록명")

    def test_crm_roster_selection_and_display(self):
        import httpx
        from eatlog_api.domains.ai import sessions, presentation
        ref = uuid4()
        self._linked_customer("가상고객",ref)
        session = dict(mode="merchant",store_id=self.store)
        alias = "인물_abcdef123456"
        for question, tool in [("고객 분석","store_customers"), ("선택한 고객 상세 보여줘","store_customer")]:
            requests = []
            def respond(client,url,json,**kwargs):
                requests.append(json)
                self.assertNotIn("가상고객",str(json))
                if len(requests)==1:
                    self.assertIn(json.get("tool_choice"),(None,"auto"))
                    self.assertIn(tool,{t["name"] for t in json["tools"]})
                    output=dict(type="function_call",name=tool,arguments="{}",call_id="lookup")
                else:
                    self.assertNotIsInstance(json.get("tool_choice"),dict)
                    output=dict(type="message",content=[dict(type="output_text",text='{"answer":"고객 조회","display_tools":[]}')])
                return httpx.Response(200,json={"status":"completed","output":[output]},request=httpx.Request("POST",url))
            ctx=harness.ScreenContext(page="crm_customers",selected_customer_ref=ref)
            with patch.object(httpx.Client,"post",respond):
                raw=agent.respond(question,[],"merchant",self.owner,self.store,ctx,trusted_history=[])
            self.assertEqual(raw["tools_used"],[tool])
            self.assertNotIn("가상고객",str(raw))
            visible=presentation.visible(raw)
            sessions._crm_display(self.conn,self.owner,session,[visible])
            self.assertEqual(visible["read_views"][0]["display_labels"][str(ref)],"가상고객")
            if tool=="store_customer":
                self.assertIn("가상고객 고객",visible["answer"])
        for total in (1,2):
            data=dict(role="assistant",content=alias+" 고객을 확인했습니다.",read_views=[
                dict(kind="store_customer_name_candidates",candidates=[dict(customer_ref=str(ref))],total=total,page_query="가상고객")])
            visible=presentation.visible(data)
            sessions._crm_display(self.conn,self.owner,session,[visible])
            self.assertNotIn(alias,visible["content"])
            self.assertEqual("가상고객 고객" in visible["content"],total==1)
            raw = {"answer": "조회 결과 " + alias + " 고객의 방문은 3회입니다.", "read_views": data["read_views"]}
            shown = presentation.visible(raw)
            sessions._crm_display(self.conn,self.owner,session,[shown])
            self.assertNotIn(alias, shown["answer"])
            self.assertEqual("가상고객 고객" in shown["answer"], total == 1)
            self.assertIn("3회", shown["answer"])
            self.assertNotIn("가상고객", raw["answer"])
        from eatlog_api.domains.ai import merchant_routing
        self.assertIn("store_customer_overview",merchant_routing.route("고객 몇 명이야?", [], "auto").names)
        self.assertIn("store_customer_visit_analysis",merchant_routing.route("이 고객 방문 분석", [], "auto",selected=ref).names)

    def _linked_customer(self, name, ref=None):
        account = uuid4()
        self.conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Synthetic')",(account,))
        self.conn.execute("INSERT INTO store_customers(id,store_id,current_account_id,display_name,status) VALUES (%s,%s,%s,%s,'active')",
                          (ref or uuid4(),self.store,account,name))

    def test_unlinked_walkin_is_not_a_personal_analysis_candidate(self):
        from eatlog_api.domains.ai.merchant import customer_analysis, crm_reads
        ref=uuid4()
        self.conn.execute("INSERT INTO store_customers(id,store_id,display_name,status) VALUES (%s,%s,'미등록가상','active')",(ref,self.store))
        self.assertFalse(extra_reads.customer_name_candidates(self.owner,self.store,"미등록가상")["candidates"])
        self.assertNotIn(str(ref),str(crm_reads.store_customers(self.owner,self.store)))
        for read in (customer_analysis.visit_analysis,customer_analysis.payment_menu_analysis,
                     customer_analysis.booking_analysis,crm_reads.store_customer,crm_reads.store_customer_attributed_payments):
            with self.assertRaises(HTTPException) as error:
                read(self.owner,self.store,ref)
            self.assertEqual(error.exception.status_code,403)

    def test_crm_name_search_never_returns_name_or_contact(self):
        for _ in range(2):
            self._linked_customer("홍 지수")
        result = extra_reads.customer_name_candidates(self.owner, self.store, "홍지수")
        self.assertTrue(result["ambiguous"])
        self.assertEqual(len(result["candidates"]), 2)
        self.assertNotIn("홍", repr(result["candidates"]))

    def test_order_and_recorded_payment_projections(self):
        visit, order = uuid4(), uuid4()
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')", (visit, self.store, self.at))
        self.conn.execute("""INSERT INTO sales_orders
            (id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
            VALUES (%s,%s,%s,'virtual_pos',%s,'paid','KRW',15000,0,15000)""",
            (order, self.store, visit, self.at))
        self.conn.execute("""INSERT INTO sales_order_items
            (id,store_id,visit_id,order_id,name_snapshot,quantity,unit_price,discount_amount,line_amount,status)
            VALUES (%s,%s,%s,%s,'국밥',2,7500,0,15000,'ordered')""",
            (uuid4(), self.store, visit, order))
        self.conn.execute("""INSERT INTO payments
            (id,store_id,order_id,amount,currency,method_code,status,paid_at)
            VALUES (%s,%s,%s,15000,'KRW','card','paid',%s)""",
            (uuid4(), self.store, order, self.at))
        detail = extra_reads.order_detail(self.owner, self.store, order)
        self.assertEqual(detail["order"]["net_amount"], "15000.00")
        self.assertNotIn("item_customer_attributions", detail["order"])
        pos = report_reads.pos_report(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(pos["popular_menu"][0]["quantity"], "2.000")
        payments = report_reads.recorded_payments(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(payments["current"][0]["paid_amount"], "15000.00")
        self.assertEqual(payments["previous"], [])
        self.assertEqual(read_views.project("store_recorded_payments", payments)["kind"], "store_recorded_payments")

    def test_complaint_projection_omits_free_text(self):
        complaint = uuid4()
        self.conn.execute("""INSERT INTO complaints
            (id,store_id,submitted_by_account_id,request_key,subject,body)
            VALUES (%s,%s,%s,%s,'Sensitive subject','Sensitive body')""",
            (complaint, self.store, self.owner, uuid4()))
        listing = extra_reads.store_complaints(self.owner, self.store)
        detail = extra_reads.store_complaint(self.owner, self.store, complaint)
        self.assertNotIn("Sensitive", repr(listing))
        self.assertNotIn("Sensitive", repr(detail))
        self.assertEqual(detail["complaint"]["status"], "open")

    def test_equal_length_booking_comparison(self):
        self.reservation("confirmed")
        result = report_reads.operations_comparison(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(result["current"]["reservation_total"], 1)
        self.assertEqual(result["previous"]["reservation_total"], 0)
        self.assertEqual(result["previous_period"]["end_date"], "2026-11-30")

    def test_default_comparison_uses_completed_store_days(self):
        result = report_reads.operations_comparison(self.owner, self.store, 7)
        yesterday = datetime.now(ZoneInfo("Asia/Seoul")).date() - timedelta(days=1)
        self.assertEqual(result["current_period"]["end_date"], yesterday.isoformat())
        self.assertEqual(result["previous_period"]["end_date"], (yesterday - timedelta(days=7)).isoformat())

    def test_current_presence_and_waiting_are_not_historical_estimates(self):
        self.waitlist("waiting", 1)
        self.waitlist("called", 2)
        visit = uuid4()
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,3,'walk_in',%s,'arrived')", (visit, self.store, self.at))
        waiting = report_reads.current_waiting(self.owner, self.store)
        present = report_reads.current_visits(self.owner, self.store)
        self.assertEqual((waiting["waiting_teams"], waiting["called_teams"]), (1, 1))
        self.assertEqual((waiting["waiting_people"], waiting["called_people"]), (2, 2))
        self.assertIsNone(waiting["estimated_minutes"])
        self.assertEqual((present["visit_count"], present["guest_count"]), (1, 3))
        self.assertNotIn("customer_ref", present["visits"][0])

    def test_other_store_and_missing_permission_rejected(self):
        with self.assertRaises(HTTPException) as other:
            report_reads.operations_report(self.owner, self.other_store, 7, self.day, self.day)
        self.assertEqual(other.exception.status_code, 403)
        with self.assertRaises(HTTPException) as denied:
            report_reads.operations_report(self.denied, self.store, 7, self.day, self.day)
        self.assertEqual(denied.exception.status_code, 403)

    def test_write_stays_disabled_and_schema_rejects_store_override(self):
        with self.assertRaises(Exception):
            tools.ReportArguments.model_validate({"period_days": 7, "store_id": str(self.other_store)})
        self.assertNotIn("execute_approved_write", harness.registry("merchant"))
        self.assertIn("store_operations_report", harness.registry("merchant"))

    def test_short_followup_uses_last_verified_topic_only(self):
        history = [{"role": "user", "content": "웨이팅 몇팀잇어"},
                   {"role": "assistant", "content": "대기 현황입니다."}]
        from eatlog_api.domains.ai.merchant_routing import route
        q = "저번주랑 비교해조"
        self.assertIn("queue", route(q, history, "auto").topics)
        self.assertNotIn("queue", route("예약과 비교해줘",history,"auto").topics)
        self.assertNotIn("queue", route(q, [], "auto").topics)
        refund_history = [{"role":"user", "content":"환불 빼면 얼마 남아?"}]
        self.assertIn("sales", route(q, refund_history,"auto").topics)
        self.assertIn("store_recorded_payments",route(q,refund_history,"auto").names)
        self.assertIn("store_customer_payment_menu_analysis",route("평균 얼마씩 결제해?",[],"auto",selected=uuid4()).names)
        for message in ("김민지 고객 결제 내역 알려줘", "다른 고객 분석해줘", "선택한 고객 방문은?"):
            plan = route(message, [], "auto", selected=uuid4())
            self.assertTrue({"store_customer_name_candidates", "store_customer_visit_analysis"} <= plan.names)
            self.assertNotIn("prepare_write_preview", plan.names)

    def test_stage041_shared_refund_amounts_and_partial_then_full(self):
        visit, order, payment = uuid4(), uuid4(), uuid4()
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')", (visit, self.store, self.at))
        self.conn.execute("""INSERT INTO sales_orders(id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
                          VALUES (%s,%s,%s,'virtual_pos',%s,'paid','KRW',10000,0,10000)""", (order, self.store, visit, self.at))
        self.conn.execute("""INSERT INTO payments(id,store_id,order_id,amount,currency,method_code,status,paid_at)
                          VALUES (%s,%s,%s,10000,'KRW','card','paid',%s)""", (payment, self.store, order, self.at))
        for offset, amount in ((1, 4000), (2, 6000)):
            self.conn.execute("""INSERT INTO payment_adjustments
                (id,store_id,payment_id,source_key,kind,amount,reason,occurred_at,recorded_by_account_id)
                VALUES (%s,%s,%s,%s,'refund',%s,'Test refund',%s,%s)""",
                (uuid4(), self.store, payment, f"ai041-{offset}", amount,
                 self.at + timedelta(minutes=offset), self.owner))
        summary = report_reads.recorded_payments(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(summary["current"][0]["paid_amount"], "10000.00")
        self.assertEqual(summary["current"][0]["refund_amount"], "10000.00")
        self.assertEqual(summary["current"][0]["net_amount"], "0.00")
        refunds = report_reads.refund_records(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual((refunds["totals"][0]["count"], refunds["totals"][0]["partial_count"], refunds["totals"][0]["full_count"]), (2, 1, 1))
        self.assertNotIn("Test refund", repr(refunds))
        self.assertEqual(read_views.project("store_refunds", refunds)["kind"], "store_refunds")
        with self.assertRaises(HTTPException):
            report_reads.refund_records(self.denied, self.store, 7, self.day, self.day)

    def test_stage041_no_show_custom_range_matches_shared_status_basis(self):
        self.reservation("confirmed")
        self.reservation("grace_expired")
        self.reservation("no_show")
        self.reservation("cancelled")
        report = report_reads.no_show_report(self.owner, self.store, 15, self.day, self.day)
        self.assertEqual((report["reservation_count"], report["grace_expired_count"],
                          report["no_show_count"], report["cancelled_count"]), (4, 1, 1, 1))
        self.assertNotIn("no_show_percent", report)
        self.assertEqual(read_views.project("store_no_show_report", report)["no_show_count"], 1)
        with patch.object(report_reads.store_crm, "get_no_show_report", return_value={
            "timezone": "Asia/Seoul", "days": 7, "period_start": self.at,
            "period_end": self.at, "reservation_count": 2, "no_show_count": 1,
            "grace_expired_count": 0, "cancelled_count": 0, "daily": []}) as shared:
            self.assertEqual(report_reads.no_show_report(self.owner, self.store, 7)["no_show_count"], 1)
            shared.assert_called_once()

    def test_stage041_customer_explicit_attribution_and_partial_name(self):
        customer, member, visit, order, item, payment = (uuid4() for _ in range(6))
        self._linked_customer("김 민지",customer)
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,2,'walk_in',%s,'arrived')", (visit, self.store, self.at))
        self.conn.execute("""INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,party_role,confirmed_at)
                           VALUES (%s,%s,%s,%s,'primary',%s)""", (member, self.store, visit, customer, self.at))
        self.conn.execute("""INSERT INTO sales_orders(id,store_id,visit_id,origin,ordered_at,status,currency,gross_amount,discount_amount,net_amount)
                           VALUES (%s,%s,%s,'virtual_pos',%s,'paid','KRW',10000,0,10000)""", (order, self.store, visit, self.at))
        self.conn.execute("""INSERT INTO sales_order_items(id,store_id,visit_id,order_id,name_snapshot,quantity,unit_price,discount_amount,line_amount,status)
                           VALUES (%s,%s,%s,%s,'국밥',2,5000,0,10000,'ordered')""", (item, self.store, visit, order))
        self.conn.execute("""INSERT INTO payments(id,store_id,order_id,amount,currency,method_code,status,paid_at)
                           VALUES (%s,%s,%s,10000,'KRW','cash','paid',%s)""", (payment, self.store, order, self.at))
        self.conn.execute("""INSERT INTO payment_customer_attributions
            (payment_id,order_id,store_id,visit_id,visit_customer_id,confirmed_by_account_id,confirmed_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""", (payment, order, self.store, visit, member, self.owner, self.at))
        basket = customer_analysis.payment_menu_analysis(self.owner, self.store, customer)
        self.assertEqual(basket["attributed_menus"], [])
        self.assertEqual(basket["paid_order_menus"], [dict(name="국밥",quantity="2.000",order_count=1)])
        self.conn.execute("""INSERT INTO item_customer_attributions
            (id,store_id,visit_id,order_item_id,visit_customer_id,attributed_quantity,attribution_kind,confirmed_at)
            VALUES (%s,%s,%s,%s,%s,1,'personal',%s)""", (uuid4(), self.store, visit, item, member, self.at))
        self.conn.execute("""INSERT INTO payment_adjustments
            (id,store_id,payment_id,source_key,kind,amount,reason,occurred_at,recorded_by_account_id)
            VALUES (%s,%s,%s,'ai041-customer','refund',2000,'Private reason',%s,%s)""",
            (uuid4(), self.store, payment, self.at + timedelta(minutes=1), self.owner))
        candidates = extra_reads.customer_name_candidates(self.owner, self.store, "민지")
        self.assertEqual(candidates["candidates"][0]["customer_ref"], str(customer))
        self.assertNotIn("김", repr(candidates))
        visits = customer_analysis.visit_analysis(self.owner, self.store, customer)
        bookings = customer_analysis.booking_analysis(self.owner, self.store, customer)
        money = customer_analysis.payment_menu_analysis(self.owner, self.store, customer)
        self.assertEqual(visits["visit_count"], 1)
        self.assertIsNone(visits["average_interval_days"])
        self.assertEqual(bookings["reservation_count"], 0)
        self.assertEqual(money["payment_totals"][0]["remaining_amount"], "8000.00")
        self.assertEqual(money["paid_order_menus"], [])
        self.assertEqual(money["attributed_menus"][0]["quantity"], "1.000")
        self.assertNotIn("Private reason", repr(money))
        with self.assertRaises(HTTPException):
            customer_analysis.payment_menu_analysis(self.denied, self.store, customer)
        with self.assertRaises(HTTPException):
            customer_analysis.visit_analysis(self.owner, self.other_store, customer)

    def test_stage041_review_empty_and_tool_registry(self):
        report = extra_reads.review_report(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual(report["status"], "no_results")
        self.assertEqual(report["replied_count"], 0)
        self.assertEqual(read_views.project("store_review_report", report)["status"], "no_results")
        with self.assertRaises(HTTPException):
            extra_reads.review_report(self.denied, self.store, 7, self.day, self.day)
        registry = harness.registry("merchant")
        for name in ("store_refunds", "store_no_show_report", "store_review_report",
                     "store_customer_visit_analysis", "store_customer_booking_analysis",
                     "store_customer_payment_menu_analysis"):
            self.assertIn(name, registry)
        self.assertNotIn("execute_approved_write", registry)

    def test_stage041_published_review_reply_is_card_only(self):
        customer, store_customer, visit, member, review, reply = (uuid4() for _ in range(6))
        self.conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer','Synthetic')", (customer,))
        self.conn.execute("INSERT INTO store_customers(id,store_id,display_name,status) VALUES (%s,%s,'Synthetic','active')", (store_customer, self.store))
        self.conn.execute("INSERT INTO visits(id,store_id,party_size,entry_channel,arrived_at,status) VALUES (%s,%s,1,'walk_in',%s,'arrived')", (visit, self.store, self.at))
        self.conn.execute("""INSERT INTO visit_customers(id,store_id,visit_id,store_customer_id,account_id_at_confirmation,party_role,confirmed_at)
                           VALUES (%s,%s,%s,%s,%s,'primary',%s)""", (member, self.store, visit, store_customer, customer, self.at))
        self.conn.execute("""INSERT INTO reviews(id,account_id,store_id,visit_id,request_key,rating,body,created_at)
                           VALUES (%s,%s,%s,%s,%s,4,'Private review text',%s)""",
                          (review, customer, self.store, visit, uuid4(), self.at))
        self.conn.execute("""INSERT INTO review_replies(id,review_id,store_id,author_account_id,body,status,created_at)
                           VALUES (%s,%s,%s,%s,'Public reply text','published',%s)""",
                          (reply, review, self.store, self.owner, self.at))
        report = extra_reads.review_report(self.owner, self.store, 7, self.day, self.day)
        self.assertEqual((report["review_count"], report["replied_count"], report["unanswered_count"]), (1, 1, 0))
        self.assertEqual(read_views.project("store_review_report", report)["reviews"][0]["store_reply"]["body"], "Public reply text")
        self.assertNotIn("Private review text", repr(report))
        self.assertNotIn("Public reply text", repr(ModelBoundary().minimize(report)))

    def test_stage041_customer_homonyms_require_explicit_selection(self):
        for name in ("김민지", "김 민지"):
            self._linked_customer(name)
        found = extra_reads.customer_name_candidates(self.owner, self.store, "민지")
        self.assertTrue(found["ambiguous"])
        self.assertEqual(len(found["candidates"]), 2)
        self.assertNotIn("민지", repr(found))
        self.assertEqual(agent.classify_question("이 고객 몇 번 왔어?", "merchant"), "merchant_data")
