import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from docx import Document
from pypdf import PdfReader

from eatlog_api.domains.ai import conversation_reports as reports, report_files


def sample():
    period = {"start":"2026-12-01","end_exclusive":"2026-12-08"}
    rows = [{"role":"user","content":"방문 비교","created_at":"2026-12-10"},
            {"role":"assistant","content":"방문 인원이 증가했습니다.","created_at":"2026-12-10",
             "read_views":[{"kind":"store_visit_comparison","current":{**period,"guest_count":37},
                            "previous":{"start":"2026-11-24","end_exclusive":"2026-12-01","guest_count":0}},
                           {"kind":"external_references","data":[{"title":"행사 안내","excerpt":"공개 행사 일정",
                                                                  "url":"https://example.org/event"}]}]}]
    outline = reports.Outline(report_title="방문 분석", summary="방문 현황을 비교했습니다.",
        analysis_sections=[reports.Section(category="AI 분석", heading="방문 변화",
                                          body="직전 기간보다 방문 인원이 증가했습니다.", messages=[2])])
    return reports.evidence(rows), outline


class ReportFiles(TestCase):
    def test_partial_invalid_charts_keep_valid_chart_and_strategy_risk(self):
        material, outline = sample()
        data = outline.model_dump()
        chart = dict(title="기간별 방문 변화", type="column", indices=[0,1], insight="방문 인원이 늘었습니다.")
        data["chart_plan"] = [dict(chart, indices=[0,0]), chart]
        data["strategies"] = [dict(priority="우선", rationale="방문 증가", action="혼잡 시간 확인",
                                  expected_effect="대기 완화", indicator="대기 시간", messages=[2],
                                  risk="대기 시간이 늘면 중단합니다.")]
        checked = reports.parse_outline(json.dumps(data), material)
        self.assertEqual([c.indices for c in checked.chart_plan], [[0,1]])
        self.assertIn("대기 시간이 늘면 중단합니다.", " ".join(report_files.strategy_lines(checked.strategies[0].model_dump())))
        data["chart_plan"] = [dict(chart, indices=[99,1])]
        checked = reports.parse_outline(json.dumps(data), material)
        self.assertIsNone(checked.chart_plan)
        self.assertEqual(len(checked.strategies), 1)

    def test_title_keeps_requested_metric_after_summary(self):
        import httpx
        period = {"start_date":"2026-12-12","end_date":"2026-12-18"}
        view = dict(kind="store_recorded_payments", period=period,
                    current=[dict(currency="KRW",paid_amount="880000",refund_amount="0",net_amount="880000")],
                    previous=[dict(currency="KRW",paid_amount="1230000",refund_amount="160000",net_amount="1070000")],
                    previous_start="2026-12-05",previous_end="2026-12-11")
        material = reports.evidence([
            dict(role="user",content="매출분석",created_at="2026-12-18"),
            dict(role="assistant",content="순액은 감소했습니다. 방문 건수와 결제 기준은 다릅니다.",
                 read_views=[view],created_at="2026-12-18"),
            dict(role="user",content="짧게 설명해봐",created_at="2026-12-18"),
            dict(role="assistant",content="매출이 줄었습니다.",created_at="2026-12-18")])
        report = reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material,use_saved_evidence=True)
        with patch.dict("os.environ", MANUS_API_KEY="fixture"), patch.object(
                reports.manus_report,"draft") as post:
            for title in ("가상 POS 결제 기록과 방문 건수의 구분","매출 감소와 직전 기간 실적 비교"):
                post.return_value = json.dumps({"report_title":title})
                result = reports.edition_title(material, report)
                data = json.dumps(post.call_args.args[2], ensure_ascii=False)
                self.assertEqual(json.loads(data)["requested_subjects"],["매출"])
                self.assertNotIn("짧게 설명해봐",data)
                self.assertIn("매출",result)
                self.assertNotIn("방문 건수",result)
            self.assertEqual(result,title)
            self.assertEqual(post.call_count,2)

    def test_title_is_validated_as_a_whole(self):
        material, _ = sample()
        for bad in ("방문 비교", "방문 비교 분석 보고서?", "인물_aaaaaaa 방문",
                    "문의 010-0000-0000", "매출 50% 성장 목표", "고객명: 김가상"):
            self.assertIsNone(reports.checked_title(bad, material, {"percent":30}))
        title = "방문 추이와 매출 30% 성장 목표"
        self.assertEqual(reports.checked_title(title, material, {"percent":30}), title)

    def test_editor_owns_chart_and_sections_even_when_a_strategy_has_no_evidence(self):
        material, outline = sample()
        data=outline.model_dump()
        data["strategies"]=[dict(action="근거 없는 운영 전략")]
        data["chart_plan"]=[dict(title="기간별 방문 인원 변화",type="column",indices=[0,1],insight="방문 인원 증가")]
        with patch.dict("os.environ",MANUS_API_KEY="fixture"),patch.object(reports.manus_report,"draft",return_value=json.dumps(data)):
            report=reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material)
        self.assertEqual(report["editor"],"manus")
        self.assertFalse(report["strategies"])
        self.assertEqual([{k:s[k] for k in reports.Section.model_fields} for s in report["analysis_sections"]],
                         data["analysis_sections"])
        self.assertEqual(report["analysis_sections"][0]["metric_indices"],[0,1])
        self.assertEqual([p["value"] for p in report["charts"][0]["data"]],[0,37])
        for fmt in ("json","pdf","docx"):
            self.assertTrue(report_files.render(report,fmt))
        reports.refresh_saved(report,material)
        self.assertEqual(report["charts"][0]["series"],"manus")
        self.assertEqual(report["charts"][0]["insight"],"방문 인원 증가")
        data["chart_plan"][0]["title"]=material["conversation"][0]["text"]
        self.assertIsNone(reports.parse_outline(json.dumps(data),material).chart_plan)
        data["chart_plan"][0]["title"]="기간별 방문 인원 변화"
        for bad in ([0,0],[0,20],[-1,0],[1,0]):
            data["chart_plan"][0]["indices"]=bad
            self.assertIsNone(reports.parse_outline(json.dumps(data),material).chart_plan)

    def test_files_share_grounded_values_and_korean(self):
        material, outline = sample()
        with patch.object(reports, "compose", return_value=outline) as model:
            key = (uuid4(),uuid4(),uuid4(),"검수 매장")
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: reports.get_report(*key, material), range(4)))
            self.assertEqual(model.call_count,1)
            report = results[0]
            self.assertEqual(report["report_title"], outline.report_title)
            changed = {**material, "conversation":material["conversation"]+[{"role":"user","text":"다시 검토"}]}
            reports.get_report(*key,changed)
            self.assertEqual(model.call_count,2)
        data = json.loads(report_files.render(report,"json"))
        self.assertEqual(data["metrics"][1]["value"],37)
        self.assertEqual(data["sources"][0]["url"],"https://example.org/event")
        pdf = PdfReader(BytesIO(report_files.render(report,"pdf")))
        extracted = "\n".join(p.extract_text() for p in pdf.pages)
        for term in ["검수 매장","방문 분석","37명","2026-12-07","행사 안내"]:
            self.assertIn(term,extracted)
        fonts = [font.get_object() for page in pdf.pages for font in page["/Resources"]["/Font"].get_object().values()]
        self.assertTrue(any("/FontFile2" in f["/FontDescriptor"] and "/ToUnicode" in f
                            for f in fonts if "/FontDescriptor" in f))
        blob = report_files.render(report,"docx")
        doc = Document(BytesIO(blob))
        self.assertEqual(doc.tables[1].rows[2].cells[2].text,"37명")
        doc.tables[1].rows[2].cells[2].text = "편집 확인"
        edited = BytesIO()
        doc.save(edited)
        self.assertEqual(Document(edited).tables[1].rows[2].cells[2].text,"편집 확인")
        with ZipFile(BytesIO(blob)) as z:
            self.assertIn(b"https://example.org/event",z.read("word/_rels/document.xml.rels"))

    def test_payment_composition_uses_observed_values(self):
        def analyse(paid, refund, net, confirmed, unknown):
            totals = dict(currency="KRW", paid_amount=paid, refund_amount=refund, net_amount=net,
                          attributed_amount=confirmed, unattributed_amount=unknown)
            material = reports.evidence([
                {"role":"user", "content":"매출을 분석해 주세요", "created_at":"2026-12-10"},
                {"role":"assistant", "content":"결제 조회", "created_at":"2026-12-10",
                 "read_views":[{"kind":"store_visit_summary","start":"2026-12-01","end":"2026-12-08",
                                "visit_count":3,"paid_totals_by_currency":[totals]}]}])
            return reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material,use_saved_evidence=True)

        with patch.object(reports, "compose", side_effect=AssertionError("offline only")):
            report = analyse("250", "60", "190", "100", "150")
            self.assertEqual(report["report_title"], "매장 매출 분석 보고서")
            charts = {chart["type"]: chart for chart in report["charts"]}
            self.assertEqual([point["percent"] for point in charts["donut"]["data"]], ["76.0","24.0"])
            self.assertEqual([point["percent"] for point in charts["stacked"]["data"]], ["40.0","60.0"])
            for chart in charts.values():
                for point in chart["data"]:
                    self.assertEqual(point["exact_value"], report["metrics"][point["metric_index"]]["exact_value"])
            self.assertTrue(report["strategies"])
            for invalid in [("0","0","0","0","0"), ("250","60","210","170","150")]:
                self.assertFalse(any(c["type"] in {"donut","stacked"} for c in analyse(*invalid)["charts"]))

    def test_redaction_and_invalid_evidence(self):
        material, outline = sample()
        self.assertNotIn("010-1234-5678", reports.clean("전화 010-1234-5678"))
        outline.analysis_sections[0].messages=[999]
        with patch.object(reports,"compose",return_value=outline), self.assertRaises(ValueError):
            reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material)


    def test_daily_tables_preserve_sparse_values_and_observation_scope(self):
        from eatlog_api.domains.ai.report_files import daily_tables
        def point(day, field, value, stamp="first"):
            return dict(period={"date":day}, field=field, name=field, value=value,
                        exact_value=str(value), unit="건", period_status="기간 종료",
                        classification="actual", basis="visits", recorded_at=stamp)
        data = [point("2026-12-01","방문",0), point("2026-12-02","방문",0),
                point("2026-12-03","방문",0), point("2026-12-03","예약",3),
                point("2026-12-03","방문",1,"later")]
        tables, rest = daily_tables("운영",data,False)
        self.assertEqual(tables[0][2][1],["2026-12-01 ~ 2026-12-02 (2일)","0","기록 없음"])
        self.assertEqual(tables[0][2][2],["2026-12-03","0","3"])
        self.assertEqual(rest,[data[-1]])
        self.assertEqual(len(daily_tables("운영",data,True)[0][0][2]),4)

    def test_topic_kpis_and_exact_daily_series(self):
        rows = [{"role":"user","content":"매출과 정산에 대해 분석해 줘","created_at":"2026-12-10"},
                {"role":"assistant","content":"조회","created_at":"2026-12-10T13:00:00+09:00","read_views":[
                    {"kind":"store_today_operations","date":"2026-12-10","reservation_count":2},
                    {"kind":"store_daily_report","period_start":"2026-12-09","period_end":"2026-12-10",
                     "paid_totals_by_currency":[{"currency":"KRW","paid_amount":"9007199254740993.01"}],
                     "daily":[{"date":day,"net_totals_by_currency":[{"currency":"KRW","net_amount":v}]}
                              for day,v in [("2026-12-09","100.01"),("2026-12-10","-10.10")]]}]}]
        material = reports.evidence(rows)
        r = reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material,use_saved_evidence=True)
        self.assertIn("매출",r["analysis_purpose"])
        self.assertNotIn("reservation_count",[r["metrics"][i]["field"] for i in r["key_metric_indices"]])
        self.assertTrue(any(m["exact_value"]=="9007199254740993.01" for m in r["metrics"]))
        pts = [r["metrics"][i] for i in r["charts"][0]["indices"]]
        self.assertEqual([m["period_status"] for m in pts],["기간 종료","집계 진행 중"])
        for fmt in ("docx","pdf","json"):
            self.assertTrue(report_files.render(r,fmt))

    def test_kpi_and_chart_selection_follow_the_requested_subject(self):
        views = [{"kind":"store_operations_report","period":{"start_date":"2026-12-01","end_date":"2026-12-09"},
                  "reservation_total":4,"reservation_by_status":{"confirmed":3,"cancelled":1},
                  "waitlist_total":3,"average_wait_minutes":5},
                 {"kind":"store_repeat_visits","period":{"date":"2026-12-09"},
                  "identified_customers":3,"returning_customers":2},
                 {"kind":"store_pos_report","period":{"date":"2026-12-09"},
                  "popular_menu":[{"name":"차","quantity":"7","currency":"KRW"},{"name":"죽","quantity":"2","currency":"KRW"}]}]
        for topic, field in [("예약","reservation_total"),("고객","returning_customers"),
                             ("웨이팅","waitlist_total"),("메뉴","menu_quantity:KRW"),("이벤트",None)]:
            material = reports.evidence([{"role":"user","content":topic+" 분석","created_at":"2026-12-10"},
                                         {"role":"assistant","content":"조회 결과","created_at":"2026-12-10","read_views":views}])
            r = reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material,use_saved_evidence=True)
            keys = [r["metrics"][i]["field"] for i in r["key_metric_indices"]]
            if field:
                self.assertIn(field,keys)
            else:
                self.assertEqual(keys,[])
                self.assertEqual(r["charts"],[])
            if topic == "예약":
                series = next(x for x in r["charts"] if x["title"]=="예약 상태별 비중")
                self.assertEqual([r["metrics"][i]["exact_value"] for i in series["indices"]],["75.0","25.0"])
            if topic == "메뉴":
                self.assertEqual(len(r["charts"]),1)
                self.assertEqual([r["metrics"][i]["value"] for i in r["charts"][0]["indices"]],["7","2"])

    def test_manus_omits_chat_turns_in_export(self):
        material, expected = sample()
        prompt = "이번 상담의 결과를 보고서로 만들어 주세요."
        material["conversation"][0]["text"] = prompt
        expected.summary = prompt + " 챗봇: 더 궁금한 점이 있나요? 방문 추이를 검토합니다."
        with patch.dict("os.environ", MANUS_API_KEY="fixture"), patch.object(
                reports.manus_report, "draft", return_value=expected.model_dump_json()):
            report = reports.get_report(uuid4(),uuid4(),uuid4(),"가상 매장",material)
        self.assertEqual(report["summary"],"방문 추이를 검토합니다.")
        content = report_files.render(report,"json").decode("utf8")
        self.assertNotIn(prompt,content)
        self.assertNotIn("더 궁금한",content)

    def test_manus_editor_contract(self):
        import httpx
        material, expected = sample()
        requests = []
        def respond(req):
            requests.append(req)
            self.assertEqual(req.headers["x-manus-api-key"], "fixture")
            if req.method == "POST":
                self.assertEqual(req.url.path, "/v2/task.create")
                self.assertEqual(set(json.loads(req.content)), {"message"})
                self.assertNotIn("example.org/event", req.content.decode())
                return httpx.Response(200, json=dict(ok=True,task_id="test"))
            self.assertEqual(req.url.path, "/v2/task.listMessages")
            return httpx.Response(200,json=dict(ok=True,task_id="test",messages=[
                dict(type="status_update",status_update=dict(agent_status="stopped")),
                dict(type="assistant_message",assistant_message=dict(content=expected.model_dump_json()))]))
        client = httpx.Client
        with patch.dict("os.environ",MANUS_API_KEY="fixture"), patch.object(
                httpx,"Client",side_effect=lambda **kw: client(transport=httpx.MockTransport(respond),**kw)), patch(
                "time.sleep"):
            self.assertEqual(reports.compose(material),expected)
            self.assertEqual([r.method for r in requests], ["POST","GET"])

    def test_manus_summary_and_refs_survive_export(self):
        material, expected = sample()
        with patch.dict("os.environ", MANUS_API_KEY="fixture"), patch.object(
                reports.manus_report, "draft", return_value=expected.model_dump_json()) as draft:
            args = (uuid4(),uuid4(),uuid4(),"가상 매장",material)
            report = reports.get_report(*args)
            self.assertEqual(report["summary"],expected.summary)
            self.assertEqual(report["editor"],"manus")
            for fmt in ("docx","json","pdf"):
                self.assertTrue(report_files.render(reports.get_report(*args), fmt))
            draft.assert_called_once()
            expected.analysis_sections[0].messages = [99]
            draft.return_value = expected.model_dump_json()
            fallback = reports.get_report(uuid4(),*args[1:])
            self.assertNotIn("editor",fallback)
            self.assertNotEqual(fallback["summary"], expected.summary)

    def test_pos_quantities_keep_period_and_zero(self):
        rows = [{"role":"assistant","content":"메뉴 판매 현황","created_at":"2026-12-10",
                 "read_views":[{"kind":"store_pos_report",
                                "period":{"start_date":"2026-12-01","end_date":"2026-12-07"},
                                "popular_menu":[{"name":"차","quantity":"0","currency":"KRW"}]}]}]
        m = reports.evidence(rows)["metrics"][0]
        self.assertEqual((m["value"],m["unit"],m["name"]),("0","개","차 판매량"))
        self.assertEqual(report_files.period_text(m["period"]),"2026-12-01 ~ 2026-12-07")

    def test_observation_conflict_and_latest(self):
        def row(n, at, basis):
            return {"role":"assistant","content":"집계","created_at":at,
                    "read_views":[{"kind":"store_today_operations","date":"2026-12-01","guest_count":n,"basis":basis}]}
        rows = [row(8,"2026-12-01T12:00:00+09:00","입장"), row(3,"2026-12-01T09:00:00+09:00","입장"),
                row(2,"2026-12-01T10:00:00+09:00","결제")]
        result = reports.evidence(rows)["metrics"]
        self.assertEqual([m["value"] for m in result], [8,2])
        self.assertEqual([o["value"] for o in result[0]["observations"]], [3,8])
        result = reports.evidence([*rows,row(9,"2026-12-01T03:00:00+00:00","입장")])["metrics"]
        self.assertEqual([m["value"] for m in result if m["conflict"]], [8,9])

    def test_period_graph_and_format(self):
        material, outline = sample()
        metrics = reports.consolidate(material["metrics"] * 2)
        with patch.object(reports, "compose", return_value=outline):
            report = reports.get_report(uuid4(),uuid4(),uuid4(),"검수",{**material,"metrics":metrics})
        parts = list(report_files.blocks(report))
        self.assertEqual(sum(kind=="chart" for _,kind,_ in parts),1)
        self.assertEqual(len(parts),len({heading for heading,_,_ in parts}))
        self.assertEqual(report_files.quantity({"value":"1230000.00","unit":"KRW"}),"1,230,000원")
        self.assertEqual(report_files.quantity({"value":"18.0","unit":"개"}),"18개")
        self.assertIn("비교 기간", " ".join(report_files.cover_lines(report)))

    def test_small_report_has_no_cover_only_page(self):
        material, outline = sample()
        outline.analysis_sections *= 2
        with patch.object(reports, "compose", return_value=outline):
            report = reports.get_report(uuid4(),uuid4(),uuid4(),"검수",{**material,"metrics":[],"sources":[]})
        self.assertEqual(len(report["analysis_sections"]), 1)
        self.assertTrue(report["limitations"])
        self.assertEqual(len(PdfReader(BytesIO(report_files.render(report,"pdf"))).pages), 1)

    def test_unverified_numeric_sentence_does_not_discard_saved_snapshot(self):
        material, outline = sample()
        outline.summary = "방문 현황을 확인했습니다. 매출은 999원입니다."
        with patch.object(reports, "compose", return_value=outline) as model:
            report = reports.get_report(uuid4(), uuid4(), uuid4(), "검수", material)
        self.assertIn("37명",report["summary"])
        self.assertNotIn("999",report["summary"])
        self.assertEqual(report["metrics"], material["metrics"])
        self.assertEqual(model.call_count, 1)

    def test_invalid_editorial_json_keeps_only_recorded_evidence(self):
        material, _ = sample()
        invalid = {"output": [{"content": [{"type": "output_text", "text": "{}"}]}]}
        outline = reports.parse_outline("{}", material)
        self.assertTrue(all(plan.messages == [2] for plan in outline.strategies))
        self.assertEqual(outline.analysis_sections[0].messages, [material["metrics"][0]["message"]])
        self.assertTrue(any("저장된 근거" in section.body for section in outline.analysis_sections))
        with self.assertRaises(ValueError):
            reports.parse_outline("{}", {**material, "metrics": []})

    def test_saved_evidence_retry_downloads_all_formats_without_model(self):
        material, _ = sample()
        args = (uuid4(), uuid4(), uuid4(), "검수", material)
        with patch.object(reports, "compose", side_effect=AssertionError("unexpected call")):
            saved = reports.get_report(*args, use_saved_evidence=True)
            self.assertTrue(saved["strategies"])
            for fmt in ("pdf", "docx", "json"):
                self.assertIs(reports.get_report(*args), saved)
                self.assertTrue(report_files.render(saved, fmt))

    def test_generation_revision_invalidates_only_the_matching_snapshot(self):
        material, outline = sample()
        key = (uuid4(), uuid4(), uuid4(), "검수 매장", material)
        with patch.object(reports, "compose", return_value=outline) as model:
            before = reports.get_report(*key)
            with patch.object(reports, "REPORT_REVISION", "next-template"):
                updated = reports.get_report(*key)
                for fmt in ("pdf","docx","json"):
                    self.assertTrue(report_files.render(reports.get_report(*key), fmt))
                self.assertEqual(updated["generation_revision"], "next-template")
            self.assertIs(reports.get_report(*key), before)
            self.assertEqual(model.call_count, 2)
