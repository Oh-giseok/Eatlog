"""Synthetic public menu cases. No network or store data."""
from datetime import date
from unittest import TestCase

from eatlog_api.domains.ai import (external_search as search, market_comparison as market,
                                   price_context as pc, privacy, research_evidence, research_loop)

TODAY = date(2026, 12, 21)
CURRENT = "2026년 12월 수원시 가람식당 현재 라떼 1잔 4500원"


def post(i, text):
    return dict(title="공개 메뉴", url=f"https://example.org/menu/{i}", content=text)


def sample():
    return [post(1, "과거 라떼 1잔 4000원 | "+CURRENT+" | 이벤트 라떼 1잔 3500원"),
            post(2, CURRENT), post(3, CURRENT.replace("가람","누리").replace("4500","5000")),
            post(4, CURRENT.replace("가람","모래")),
            post(5, CURRENT.replace("가람","모래").replace("4500","5500")),
            post(6, "2026년 12월 수원시 파랑식당 라떼 1잔 9000원 (인상 전)")]


def review(docs, seconds):
    return pc.Review(findings=[
        pc.Finding(document=doc["document"], passage=part, amount=pc.AMOUNT.search(part)[0],
                   kind="promotion" if "이벤트" in part else "current_regular" if "현재" in part else "historical")
        for doc in docs for part in doc["excerpt"].split(" | ")])


def run_case(reviewer=review):
    run = research_loop.Run("synthetic", price_reviewer=reviewer)
    rows, counts = pc.screen(sample(),run,search.public_source,privacy.ModelBoundary())
    quotes, stats = market.benchmark_rows([search.public_source(r) for r in rows],"수원","라떼",TODAY)
    return quotes, {**counts,**stats}


class PriceEvidence(TestCase):
    def test_mixed_post_and_conflicts(self):
        quotes, stats = run_case()
        self.assertEqual([q["price"] for q in quotes],[4500,5000])
        self.assertEqual([stats[k] for k in ("price_historical","price_promotion","price_duplicates",
                                              "price_conflicts","price_stores","price_invalid")],[2,1,1,1,2,0])
        self.assertEqual(market.compare(quotes,"수원",15000,"기본 1잔")["median"],4750)

    def test_invented_price_or_clipped_qualifier_rejected(self):
        def bad(docs,seconds):
            data = review(docs,seconds)
            data.findings[1].amount = "9900원"
            data.findings[-1].passage = data.findings[-1].passage.split(" (")[0]
            return data
        quotes, stats = run_case(bad)
        self.assertEqual(stats["price_invalid"],2)
        self.assertEqual(stats["price_regular"],0)
        self.assertEqual(len(quotes),2)

    def test_unavailable_reviewer_does_not_promote_uncertain_quotes(self):
        def offline(*args):
            raise TimeoutError()
        quotes, stats = run_case(offline)
        self.assertEqual(stats["price_review_failed"],1)
        self.assertEqual(stats["price_unverified"],4)
        self.assertEqual(len(quotes),2)

    def test_recent_post_does_not_prove_current_price(self):
        plan = research_evidence.Plan("offer",True,(),("라떼",),(),False)
        for tag in ("인상 전","과거","예정","행사가","회원 전용","배달","옵션","세트"):
            item = search.public_source(post(1,CURRENT+" ("+tag+")"))
            self.assertFalse(market.quotes([item],"수원","라떼",TODAY))
            self.assertNotEqual(research_evidence.assess(plan,item,TODAY)[0],"직접 근거")
            self.assertFalse(search.price_excerpts([item]))

    def test_area_suffix_is_not_a_price_transition(self):
        self.assertFalse(pc.qualified("수원에서 조사한 라떼 가격"))
        self.assertTrue(pc.qualified("4,500원에서 변경"))

    def test_only_dated_and_unit_matched_prices_enter_statistics(self):
        source = search.public_source(post(1,CURRENT))
        post_only = dict(source,url="https://example.org/post",published_date="2026-12-20",
                         excerpt="수원시 누리식당 라떼 1잔 9000원")
        rows, stats = market.benchmark_rows([source,post_only],"수원","라떼",TODAY)
        self.assertEqual((stats["price_post_only"],stats["price_accepted"]),(1,1))
        self.assertEqual(market.compare(rows,"수원",5000,"기본 1잔")["median"],4500)
        unitless = dict(source,excerpt=CURRENT.replace("1잔 ",""))
        rows, stats = market.benchmark_rows([unitless],"수원","라떼",TODAY)
        self.assertEqual(stats["price_missing_unit"],1)
        self.assertIsNone(market.compare(rows,"수원",5000,"기본 1잔"))

    def test_whole_current_row_in_long_article(self):
        row = post(1,"과거 3000원 | "+"메뉴 소개입니다. "*80+" | "+CURRENT)
        run = research_loop.Run("synthetic",price_reviewer=review,product="라떼")
        rows, stats = pc.screen([row],run,search.public_source,privacy.ModelBoundary())
        self.assertEqual(stats["price_long_recovered"],1)
        self.assertEqual(rows[0]["content"],CURRENT)
        self.assertEqual(stats["price_unverified"],1)

    def test_classification_binds_only_server_candidates(self):
        import json
        from unittest.mock import MagicMock
        client = MagicMock()
        docs = [dict(document=8,title="메뉴",excerpt="과거 4000원 | "+CURRENT)]
        def classify(ids):
            labels = [{"candidate":i,"kind":"current_regular" if i else "historical"} for i in ids]
            client.post.return_value.json.return_value = dict(status="completed",output=[
                dict(type="message",content=[dict(type="output_text",text=json.dumps({"findings":labels}))])])
            return pc.classify(client,"test","fixture",None,docs,10)
        result = classify([1,0])
        self.assertEqual(result.findings[0].passage,CURRENT)
        self.assertEqual(result.findings[0].amount,"4500원")
        for ids in ([1,1],[2],[-1]):
            with self.assertRaises(ValueError):
                classify(ids)

    def test_mixed_products_and_arrow_keep_only_identifiable_normal_price(self):
        run = research_loop.Run("synthetic",product="라떼")
        rows = [post(10,"인상 전 라떼 1잔 4000원 → "+CURRENT),
                post(11,CURRENT.replace("가람","산들")+" | 현재 홍차 1잔 4200원")]
        def labels(docs,seconds):
            return pc.Review(findings=[
                pc.Finding(document=doc["document"], passage=line, amount=pc.AMOUNT.search(line)[0],
                           kind="historical" if "인상 전" in line else "current_regular")
                for doc in docs for line in pc.segments(doc["excerpt"])])
        run.price_reviewer=labels
        kept,stats=pc.screen(rows,run,search.public_source,privacy.ModelBoundary())
        self.assertEqual([stats["price_other_menu"],stats["price_regular"]],[1,2])
        self.assertEqual(len(kept),2)

    def test_duplicate_query_keeps_better_evidence_and_different_shops(self):
        run = research_loop.Run("synthetic",product="라떼")
        first = post(1,"수원시 가람식당 라떼 1잔 4500원")
        copy = dict(first,url=first["url"]+"?utm_source=example")
        pc.screen([first],run,search.public_source,privacy.ModelBoundary())
        rows,stats=pc.screen([copy,post(1,CURRENT),post(2,CURRENT.replace("가람","해솔"))],
                             run,search.public_source,privacy.ModelBoundary())
        self.assertEqual((stats["price_repeat_urls"],stats["price_repeat_passages"]),(2,1))
        self.assertEqual(len(rows),2)
        view=search.reference_view({"status":"ok","public_evidence":[search.public_source(r) for r in [first,copy,*rows]]})
        self.assertEqual(len(view["data"]),2)

    def test_long_menu_recovery_does_not_pair_other_price(self):
        words = "메뉴 설명입니다. "*70
        line = "수원시 순댓국 1그릇 11000원"
        data = words+"수육 20000원 "+line+" 음료 2000원"
        self.assertEqual(pc.find_menu_context(data,"순대국"),(line,None))
        dated = "2026년 12월 "+line
        self.assertEqual(pc.find_menu_context(data.replace(line,dated),"순대국"),(dated,None))
        for extra in (" (인상 전)"," 회원가"," 순댓국 13000원"):
            self.assertIsNone(pc.find_menu_context(words+line+extra,"순대국")[0])
        self.assertIsNone(pc.find_menu_context(words+"순대국 품절, 수육 20000원","순대국")[0])

    def test_undated_duplicates_are_not_comparative_evidence(self):
        src = dict(title="수원시 가람식당",excerpt="라떼 1잔 4500원",url="https://example.org/1")
        copy = dict(src,url="https://example.org/2")
        self.assertEqual(search.undated_reference_lines([src,copy]).count("4500원"),1)
        self.assertFalse(search.undated_reference_lines([src,dict(copy,excerpt="라떼 1잔 4900원")]))

    def test_unit_and_shop_identity(self):
        rows = [search.public_source(post(i,line)) for i,line in enumerate((
            CURRENT,CURRENT.replace("1잔","한잔"),CURRENT.replace("1잔","1개").replace("4500","3500"),
            CURRENT.replace("가람","누리")))]
        quotes, stats = market.benchmark_rows(rows,"수원","라떼",TODAY)
        self.assertEqual([q["price"] for q in quotes],[4500,4500])
        self.assertEqual(stats["price_conflicts"],0)
        self.assertEqual(stats["price_duplicates"],1)
