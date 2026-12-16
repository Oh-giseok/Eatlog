"""Real session endpoints and PostgreSQL, transport-only OpenAI stand-in."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from eatlog_api import auth
from eatlog_api.main import app
from eatlog_api.domains.ai import agent


class WaitlistLiveTests(unittest.TestCase):
    def test_headcounts(self):
        prior = {"store_id":"A","party_size":4}
        cases = {
            "2명":2,"두 명":2,"둘이요":2,"두명이요":2,"2묭":2,"2명이용":2,
            "친구랑 둘이":2,"저 포함 세 명":3,"성인 2명 아이 1명":3,
            "혼자요":1,"네 명인데 가능해?":4,"어른 두 명 어린이 둘이":4,
            "열두 명이요":12,"2~4명":None,"한두 명":None,"몇 명":None,
            "0명":None,"101명":None,"두 명 또는 네 명":None,"왜":4}
        for text,size in cases.items():
            with self.subTest(text=text):
                self.assertEqual(agent.waitlist_party_size(text,"A",prior),size)
        self.assertIsNone(agent.waitlist_party_size("왜","B",prior))

    def test_followup_scope(self):
        previous=[dict(role="assistant",read_views=[dict(kind="public_waitlist_policy",store_id="A",party_size=2)])]
        for phrase in ("왜","두 명이야","그럼 지금 바로 입장할 수 있어?","그럼 4명은?","이유가 뭐야?",
                       "아까 그 매장 다시 확인해 줘","자리가 남았다는 거야?","그럼 기다릴 필요 없어?"):
            self.assertTrue(agent.waitlist_followup(phrase,previous,dict(store_id="A",store_name="A")),phrase)
            self.assertFalse(agent.waitlist_followup(phrase,previous,dict(store_id="B",store_name="B")),phrase)
        for phrase in ("왜 예약이 안돼?", "다른 가게 웨이팅", "예약 취소해 줘"):
            self.assertFalse(agent.waitlist_followup(phrase,previous,dict(store_id="A",store_name="A")))

    def test_chat_and_eligibility(self):
        from customer.test_booking_storage import BookingStorageTests
        fixture=BookingStorageTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        c,store=fixture.conn,fixture.store
        table=fixture.add_table("T",1,4)
        c.execute("UPDATE stores SET is_published=true,name='검증순대국집' WHERE id=%s",(store,))
        c.execute("UPDATE floor_plan_versions SET status='published',effective_from=now()-interval '1 day' WHERE id=%s",(fixture.plan,))
        for weekday in range(7):
            c.execute("""INSERT INTO operating_hours(id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                        VALUES (%s,%s,%s,'open','00:00','23:59:59.999999',false)""",(uuid4(),store,weekday))
        token=uuid4().hex
        c.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                  (auth.digest(token),fixture.owner))
        client=self.enterContext(TestClient(app))
        client.cookies.set(auth.COOKIE,token)
        session=client.post("/ai/sessions",json={"mode":"customer","request_key":str(uuid4())})
        self.assertEqual(session.status_code,201,session.text)
        path="/ai/sessions/"+session.json()["id"]+"/messages"
        url=f"/customer/stores/{store}/waitlist-eligibility"
        self.enterContext(patch.dict(os.environ,OPENAI_API_KEY="fixture",EATLOG_OPENAI_MODEL="test-model"))
        def ask(text,size,code,expected):
            outputs=[]
            def model(request):
                body=json.loads(request.content)
                self.assertIn("api.openai.com",str(request.url))
                if not outputs:
                    if size is None:
                        name="search_public_stores"
                        args={"query":"검증순대국집"}
                    else:
                        ctx=body["instructions"].split("context (reference only; recheck all data): ")[1]
                        ref=json.JSONDecoder().raw_decode(ctx)[0]["store_id"]
                        name="public_waitlist_policy"
                        args={"store_id":ref,"party_size":1}
                elif outputs[-1]=="search_public_stores":
                    name="public_waitlist_policy"
                    args={"store_id":json.loads(body["input"][-1]["output"])["stores"][0]["id"],"party_size":1}
                else:
                    facts=json.loads(body["input"][-1]["output"])["answer_facts"]
                    self.assertEqual(facts["party_size"],size)
                    if size:
                        self.assertIn(expected,facts["guidance"])
                    bad="접수 불가 사유는 조회되지 않았어요."
                    if "text" in body:
                        bad=json.dumps(dict(answer=bad,display_tools=[]))
                    item=dict(type="message",content=[dict(type="output_text",text=bad)])
                    return httpx.Response(200,json=dict(status="completed",output=[item]))
                outputs.append(name)
                item=dict(type="function_call",name=name,arguments=json.dumps(args),call_id=str(len(outputs)))
                return httpx.Response(200,json=dict(status="completed",output=[item]))
            if size:
                preview=client.get(url,params={"party_size":size}).json()
                self.assertEqual(preview["detail_code"],code)
            cls=httpx.Client
            with patch.object(agent.httpx,"Client",side_effect=lambda **kw:cls(transport=httpx.MockTransport(model))):
                reply=client.post(path,json={"message":text,"request_key":str(uuid4())})
            self.assertEqual(reply.status_code,201,reply.text)
            result=reply.json()
            self.assertIn(expected,result["answer"])
            self.assertNotIn("사유는 조회되지",result["answer"])
            self.assertFalse(result.get("confirmations"))
            if size:
                self.assertIn(preview["guidance"],result["answer"])
            self.assertEqual(outputs.count("public_waitlist_policy"),1)
        def current_status(text, phrase):
            reply = client.post(path, json={"message": text, "request_key": str(uuid4())})
            self.assertEqual(reply.status_code, 201, reply.text)
            result = reply.json()
            self.assertIn(phrase, result["answer"])
            self.assertIn("my_waitlist", result["tools_used"])
            self.assertNotIn("순번 확인 불가", result["answer"])
            return result

        snapshot = current_status("검증순대국집 웨이팅 현황", "바로 입장")
        self.assertIn("1인 기준", snapshot["answer"])
        self.assertIsNone(snapshot["read_views"][0]["party_size"])
        ask("순대국집 웨이팅하고싶음",None,None,"몇 분")
        ask("2묭",2,"WALK_IN","바로 입장")
        ask("왜",2,"WALK_IN","바로 입장")
        block=uuid4()
        c.execute("""INSERT INTO seating_blocks(id,store_id,resource_id,starts_at,ends_at,reason)
                     VALUES (%s,%s,%s,now()-interval '5 minutes',now()+interval '1 hour','test')""",(block,store,table))
        ask("그럼 지금 바로 입장할 수 있어?",2,"AVAILABLE","신청이 가능")
        current_status("검증순대국집 2명 대기 순번 알려줘", "신청이 가능")
        c.execute("UPDATE seating_blocks SET ends_at=now()-interval '1 minute' WHERE id=%s",(block,))
        ask("네 명이면 가능해?",4,"WALK_IN","바로 입장")
        ask("그럼 6명은?",6,"PARTY_UNSUPPORTED","수용")
        c.execute("UPDATE operating_policies SET waitlist_enabled=false WHERE id=%s",(fixture.policy,))
        ask("2명이용",2,"WAITLIST_DISABLED","운영하지")
        disabled = client.get(url, params={"party_size":2}).json()
        self.assertFalse(disabled["can_join"])
        self.assertEqual(disabled["admission_code"], "WALK_IN")
        self.assertIn("바로 입장", disabled["guidance"])
        self.assertEqual(client.get(url,params={"party_size":6}).json()["admission_code"],"PARTY_UNSUPPORTED")
        c.execute("UPDATE seating_blocks SET ends_at=now()+interval '1 hour' WHERE id=%s",(block,))
        occupied = client.get(url,params={"party_size":2}).json()
        self.assertFalse(occupied["can_join"])
        self.assertEqual(occupied["admission_code"],"SEAT_RESTRICTED")
        self.assertNotIn("신청이 가능",occupied["guidance"])
        c.execute("UPDATE seating_blocks SET ends_at=now()-interval '1 minute' WHERE id=%s",(block,))
        c.execute("UPDATE operating_policies SET waitlist_enabled=true WHERE id=%s",(fixture.policy,))
        c.execute("INSERT INTO operating_exceptions(id,store_id,service_date,is_closed) VALUES (%s,%s,(now() AT TIME ZONE 'Asia/Seoul')::date,true)",(uuid4(),store))
        ask("왜",2,"TEMP_CLOSED","휴무")
        self.assertEqual(c.execute("SELECT count(*) AS n FROM waitlist_entries WHERE store_id=%s",(store,)).fetchone()["n"],0)
        c.execute("""INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                     queue_number,party_size,status,registered_at)
                     VALUES (%s,%s,%s,%s,current_date,1,2,'test-queued',now())""",
                  (uuid4(),store,fixture.owner,fixture.policy))
        ask("왜",2,"ALREADY_WAITING","이미 신청")
        other = uuid4()
        c.execute("""INSERT INTO waitlist_entries(id,store_id,requested_by_account_id,policy_id,service_date,
                     queue_number,party_size,status,registered_at)
                     VALUES (%s,%s,%s,%s,current_date,2,2,'waiting',now())""",
                  (other,store,fixture.other,fixture.policy))
        mine = current_status("내 웨이팅 순서", "첫 번째")
        self.assertNotIn(str(other), json.dumps(mine))
        result = agent.current_queue_reply("내 대기 현황", fixture.other, {})
        self.assertIn("2번째", result["answer"])
        self.assertIn("앞에 1팀", result["answer"])
        entries = result["read_views"][0]["entries"]
        self.assertEqual([item["entry_id"] for item in entries], [str(other)])
        self.assertNotIn("waiting_team_count", entries[0])
        c.execute("UPDATE waitlist_entries SET is_active=false,status='cancelled',cancelled_at=now() WHERE id=%s", (other,))
        ended = agent.current_queue_reply("내 웨이팅 현황", fixture.other, {})
        self.assertIn("신청 중인 웨이팅이 없어요", ended["answer"])
        self.assertFalse(ended["read_views"])
