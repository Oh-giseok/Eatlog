"""Local menu retrieval and denominator tests. Offline synthetic public content."""
from datetime import date
import json
from unittest import TestCase
from unittest.mock import patch
import httpx

from eatlog_api.domains.ai import (
    external_search as search, market_comparison as market, menu_sources as sources,
    public_provider as provider, research_evidence as evidence, research_loop as loop,
)

PROFILE = "https://www.diningcode.com/profile.php?rid=AbC123xyZ9"
PLAN = evidence.Plan("offer",True,("순대국","수원"),("순대국","수원"),(),False,
                     area="수원",local=True)
MONTH = date.today().strftime("%Y년 %m월")


class MenuSources(TestCase):
    def test_grade_separation_and_card(self):
        run=loop.Run("test",product="순대국",market_scope={"area":"수원"})
        def listing(name,idx,text):
            return dict(title=name+" - 수원시 순대국",url=PROFILE[:-1]+str(idx),content=text)
        rows=[listing("다온",1,"순대국 12000원"),listing("다온",2,"순대국 12000원"),
              listing("마루",3,"순대국 10000원"),listing("나래",4,"순대국 1그릇 15000원"),
              listing("초롱",5,"순대국 9000원"),listing("초롱",6,"순대국 9500원"),
              listing("하늘",7,"2020년 1월 순대국 7000원")]
        sources.prepare(rows,run,PLAN,date.today(),"directory",None)
        run.undated_references=[search.public_source(rows[0]),dict(title="새봄 - 수원시 순대국",url=PROFILE,excerpt="순대국 6500원")]
        valid=[dict(title="메뉴판",url="https://example.org/a",excerpt=f"{MONTH} 수원시 가람식당 순대국 1그릇 13000원")]
        stats=sources.coverage(run,valid,date.today())
        self.assertEqual([stats["price_grade_"+k] for k in "abcd"],[1,3,1,2])
        self.assertEqual(stats["price_listing_conflicts"],1)
        self.assertEqual(len(run.undated_references),1)
        views=[dict(kind="decision_options")]
        text=sources.display_grades(run.price_grades,views)
        self.assertIn("11,000원",text)
        self.assertNotIn("https",text)
        self.assertEqual([s["median"] for s in views[0]["price_grades"]["samples"]],[11000,15000])
        self.assertEqual(market.quotes(valid,"수원","순대국",date.today())[0]["price"],13000)

    def test_a_takes_precedence_and_unsafe_rows_stay_out(self):
        run=loop.Run("test",product="순대국",market_scope={"area":"수원"})
        src=dict(title="다온 - 수원시 순대국",url=PROFILE,excerpt="순대국 12000원")
        for line in ("순대국 12000원 회원 전용","순대국 12000원 후기","특순대국 12000원",
                     "순대국 12000원~","순대국 12000원 배달"):
            sources.collect_listing(run,src,line,date.today())
            self.assertFalse(run.listing_candidates)
        sources.collect_listing(run,src,src["excerpt"],date.today())
        self.assertTrue(run.listing_candidates)
        valid=[dict(src,excerpt=f"{MONTH} 수원시 순대국 1그릇 12000원")]
        stats=sources.coverage(run,valid,date.today())
        self.assertEqual((stats["price_grade_a"],stats["price_grade_b"]),(1,0))

    def test_old_year_and_discontinued_listings_never_reach_synthesis(self):
        run=loop.Run("test",product="순대국",market_scope={"area":"수원"})
        for text in ("2022년 메뉴판\n순대국 9000원","판매 중단\n순대국 9000원","구형 가격 순대국 9000원","2022년 기준 순대국 9000원",
                     "순대국 9000원 (현재 판매 중단)","순대국 9000원 (2023년도 메뉴판)",
                     "순대국 9000원 (폐업)","2022년 3월 순대국 9000원",
                     "인상 전 순대국 9000원","순대국 9000원 → 11000원","재작년 순대국 9000원",
                     "작년 순대국 9000원, 현재 순대국 11000원"):
            row=dict(title="다온 - 수원시 순대국",url=PROFILE,content=text)
            sources.prepare([row],run,PLAN,date(2026,12,22),"directory",None)
            self.assertFalse(run.listing_candidates,text)

    def test_contextual_prices_require_bound_semantic_review(self):
        from eatlog_api.domains.ai import price_context as pc
        def review(docs,seconds):
            return pc.Review(findings=[pc.Finding(document=i,passage=d["excerpt"],amount="9000원",kind=k)
                  for i,(d,k) in enumerate(zip(docs,["historical","current_regular"]))])
        run=loop.Run("test",product="순대국",market_scope={"area":"수원"},listing_reviewer=review)
        for idx,(shop,text) in enumerate([("마루","그 시절 순대국 9000원"),("다온","지금 매장 순대국 9000원")]):
            src=dict(title=shop+" - 수원시 순대국",url=PROFILE[:-1]+str(idx),excerpt=text)
            sources.collect_listing(run,src,text,date.today())
        self.assertEqual(len(run.listing_review),2)
        self.assertEqual(sources.coverage(run,[],date.today())["price_grade_b"],1)
        self.assertEqual(run.price_grades["samples"][0]["rows"][0]["url"],PROFILE[:-1]+"1")

    def test_public_details_only(self):
        for url in (PROFILE,"https://www.bluer.co.kr/restaurants/123"):
            self.assertTrue(provider._safe_link(url))
        for url in (PROFILE+"&token=abc",PROFILE+"#comments",PROFILE.replace("www.","private."),
                    PROFILE.replace("https:","http:"),"https://diningcode.com/list.php",
                    "https://www.bluer.co.kr/restaurants/1/reservations",
                    "https://www.bluer.co.kr.evil.example/restaurants/1"):
            self.assertFalse(provider._safe_link(url))
        self.assertFalse(provider.extract([PROFILE],run=loop.Run("offline",calls=1)))

    @patch.dict("os.environ",TAVILY_API_KEY="fixture")
    def test_menu_directory_extract_and_early_stop(self):
        bodies=[]
        def send(request):
            body=json.loads(request.content)
            bodies.append(body)
            if "urls" in body:
                self.assertEqual(body["urls"],[PROFILE])
                rows=[dict(url=PROFILE,raw_content=f"메뉴판\n{MONTH} 수원시 순대국 1그릇 12000원\n방문자 리뷰\n순대국 3000원")]
            elif "include_domains" in body:
                self.assertEqual(body["include_domains"],list(sources.MENU_SITES))
                rows=[dict(url=PROFILE,title="다온 - 수원시 순대국",content="수원시 순대국 메뉴 확인")]
            else:
                self.assertIn("공식",body["query"])
                rows=[dict(title="메뉴판",url="https://example.org/menu",
                           content=f"{MONTH} 수원시 가람식당 순대국 1그릇 13000원")]
            return httpx.Response(200,json=dict(results=rows))
        with loop.scope(limit=3) as run:
            run.product="순대국"
            run.market_scope={"area":"수원"}
            rows=search.fetch_public_sources(search.PublicTopic.MENU_PRICES,
                                             terms=PLAN,transport=httpx.MockTransport(send))
            self.assertEqual((run.calls,run.extracts),(2,1))
            self.assertEqual(len(bodies),3)
            self.assertEqual(sources.coverage(run,rows,date.today())["price_shop_coverage_bp"],10000)
            self.assertEqual({r["price"] for r in market.quotes(rows,"수원","순대국",date.today())},
                             {12000,13000})

    def test_blog_is_not_a_benchmark(self):
        run=loop.Run("test",calls=2,product="순대국",market_scope={"area":"수원"})
        self.assertEqual(provider.options(PLAN,run).domains,sources.BLOG_SITES)
        row=dict(title="후기",url="https://blog.naver.com/test/123",
                 excerpt=f"{MONTH} 수원시 새봄식당 순대국 1그릇 9000원")
        self.assertFalse(market.quotes([row],"수원","순대국",date.today()))
        self.assertEqual(sources.coverage(run,[row],date.today())["price_shop_coverage_bp"],0)
        self.assertNotIn("price_shop_coverage_bp",sources.coverage(run,[],date.today()))

    def test_per_shop_reference_and_unavailable_are_distinct(self):
        run=loop.Run("test",product="순대국",market_scope={"area":"수원"})
        run.undated_references=[dict(title="다온 - 수원시 순대국",excerpt="순대국 12000원",url=PROFILE)]
        rows=[dict(title="가격",url="https://example.org/a",excerpt=f"{MONTH} 수원시 가람식당 순대국 1그릇 11000원"),
              dict(title="소개",url="https://example.org/b",excerpt="수원시 하늘식당 순대국")]
        stats=sources.coverage(run,rows,date.today())
        self.assertEqual(sorted(run.offer_status.values()),["comparable","missing","reference"])
        self.assertEqual((stats["price_shop_coverage_bp"],stats["price_any_coverage_bp"]),(3333,6667))

    def test_menu_table_and_linebreak(self):
        for body in ("| 순대국 | 11000원 |","순대국\n11000원"):
            self.assertEqual(sources.profile_line(body,"순대국"),"순대국 11000원")

    def test_conflict_or_reviews_cannot_supply_a_menu(self):
        for text in ("방문자 리뷰\n순대국 12000원","순대국 9000원\n순대국 12000원",
                     "인상 전\n순대국 9000원","순대국 12000원 회원 전용"):
            self.assertIsNone(sources.profile_line(text,"순대국"))
