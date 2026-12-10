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
    def test_files_share_grounded_values_and_korean(self):
        material, outline = sample()
        with patch.object(reports, "compose", return_value=outline) as model:
            key = (uuid4(),uuid4(),uuid4(),"검수 매장")
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: reports.get_report(*key, material), range(4)))
            self.assertEqual(model.call_count,1)
            report = results[0]
            changed = {**material, "conversation":material["conversation"]+[{"role":"user","text":"다시 검토"}]}
            reports.get_report(*key,changed)
            self.assertEqual(model.call_count,2)
        data = json.loads(report_files.render(report,"json"))
        self.assertEqual(data["metrics"][1]["value"],37)
        self.assertEqual(data["sources"][0]["url"],"https://example.org/event")
        pdf = PdfReader(BytesIO(report_files.render(report,"pdf")))
        extracted = "\n".join(p.extract_text() for p in pdf.pages)
        for term in ["검수 매장","방문 분석","37 명","2026-12-07","행사 안내"]:
            self.assertIn(term,extracted)
        fonts = [font.get_object() for page in pdf.pages for font in page["/Resources"]["/Font"].get_object().values()]
        self.assertTrue(any("/FontFile2" in f["/FontDescriptor"] and "/ToUnicode" in f
                            for f in fonts if "/FontDescriptor" in f))
        blob = report_files.render(report,"docx")
        doc = Document(BytesIO(blob))
        self.assertEqual(doc.tables[0].rows[2].cells[2].text,"37 명")
        doc.tables[0].rows[2].cells[2].text = "편집 확인"
        edited = BytesIO()
        doc.save(edited)
        self.assertEqual(Document(edited).tables[0].rows[2].cells[2].text,"편집 확인")
        with ZipFile(BytesIO(blob)) as z:
            self.assertIn(b"https://example.org/event",z.read("word/_rels/document.xml.rels"))

    def test_redaction_and_invalid_evidence(self):
        material, outline = sample()
        self.assertNotIn("010-1234-5678", reports.clean("전화 010-1234-5678"))
        outline.analysis_sections[0].messages=[999]
        with patch.object(reports,"compose",return_value=outline), self.assertRaises(ValueError):
            reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material)


    def test_mock_responses_contract(self):
        import httpx
        material, expected = sample()
        reply = httpx.Response(200, request=httpx.Request("POST","https://example.org"),
            json={"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":expected.model_dump_json()}]}]})
        with patch.dict("os.environ",{"OPENAI_API_KEY":"fixture", "EATLOG_OPENAI_MODEL":"gpt-6-luna"}), \
             patch.object(reports.httpx,"post",return_value=reply) as send:
            self.assertEqual(reports.compose(material),expected)
            payload = send.call_args.kwargs["json"]
            self.assertEqual(send.call_count,1)
            self.assertNotIn("tools",payload)
            self.assertFalse(payload["store"])
            self.assertEqual(payload["model"],"gpt-6-luna")

    def test_pos_quantities_keep_period_and_zero(self):
        rows = [{"role":"assistant","content":"메뉴 판매 현황","created_at":"2026-12-10",
                 "read_views":[{"kind":"store_pos_report",
                                "period":{"start_date":"2026-12-01","end_date":"2026-12-07"},
                                "popular_menu":[{"name":"차","quantity":"0","currency":"KRW"}]}]}]
        m = reports.evidence(rows)["metrics"][0]
        self.assertEqual((m["value"],m["unit"],m["name"]),("0","개","차 판매량"))
        self.assertEqual(report_files.period_text(m["period"]),"2026-12-01 ~ 2026-12-07")
