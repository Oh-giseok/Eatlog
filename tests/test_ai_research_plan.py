import json
import os
import unittest
from datetime import date
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from merchant_planner import openai_areas
from eatlog_api.domains.ai import agent, external_search as search, harness


class ResearchPlanTests(unittest.TestCase):
    def test_public_concepts_and_no_unknown_identifier(self):
        plan = search.plan_terms(["에너지 절약", "김예시", "010-1234-5678"], "study", False, ())
        self.assertEqual(plan[2], ("에너지", "절약"))
        with patch.dict(os.environ, TAVILY_API_KEY="fixture"):
            with self.assertRaises(search.SearchUnavailable):
                search.fetch_public_sources(search.PublicTopic.PUBLIC, terms=("general",False,()))

    def test_statistics_preference_freshness_and_duplicates(self):
        def row(host, body, day="2026-12-01"):
            return dict(title="외식 물가",url="https://"+host,excerpt=body,published_date=day)
        rows = [row("blog.example.org","개인 의견 4%"), row("news.example.org","기사 3%"),
                row("data.go.kr","공식 발표 3%"),row("other.example.org","기사 3%"),
                row("old.go.kr","과거 2%","2020-01-01")]
        kept = search.rerank(rows,"statistics",("외식","물가"),date(2026,12,14),True)
        self.assertEqual(kept,[rows[2],rows[1]])

    def test_external_claim_requires_same_number_and_scope(self):
        result = {"status":"ok","public_evidence":[dict(title="표본 자료",url="https://example.org/a",
                                                       excerpt="업체 조사 15%")]}
        for wrong in ["전국 평균 15%", "업체 조사 5%", "업체 조사 15명"]:
            answer,_ = search.grounded_answer(result,wrong+" https://example.org/a")
            self.assertNotIn(wrong,answer)
        answer,_ = search.grounded_answer(result,"업체 조사 15% https://example.org/a")
        self.assertIn("15%",answer)

    @openai_areas("decision")
    def test_duplicate_read_reserves_last_answer(self):
        seen = []
        def reply(request):
            seen.append(json.loads(request.content))
            call = dict(type="function_call",name="store_pos_report",arguments='{"period_days":30}',call_id=str(len(seen)))
            if len(seen)==3:
                self.assertEqual(seen[-1]["tool_choice"],"none")
            return httpx.Response(200,json={"status":"completed","output":[call]})
        db = MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value = None
        client = httpx.Client
        with patch.dict(os.environ,OPENAI_API_KEY="offline",EATLOG_OPENAI_MODEL="gpt-6-luna"), \
                patch.object(agent.auth,"connection",return_value=db), \
                patch.object(agent.httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(reply))), \
                patch.object(harness.tools,"execute",return_value={"status":"no_results"}) as execute:
            result = agent.respond("판매 추이를 분석해 줘",[],"merchant",uuid4(),uuid4())
        self.assertEqual(execute.call_count,1)
        self.assertEqual(len(seen),3)
        self.assertIn("완료하지 못했습니다",result["answer"])
        self.assertFalse(result["confirmations"])
