import unittest
import io
import subprocess
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from local_report_processor import anc_analysis_text, calculated_anc, validated_anc, vision_page_images, select_cbc_pdf_pages, LocalInputError
from report_processor import _analyze_document, process_medical_report, ReportInputError, ReportServiceError, _vision_transcription
from recommendation_engine import get_recommendation


REPORT = """Patient: Priya Example
UHID: HOSP-123456
Phone: 9876543210
WBC 6.0 x10^9/L
Neutrophils 55%
ANC 3.3 x10^9/L
Hemoglobin 12 g/dL
Platelets 230
"""


class AncAnalysisTests(unittest.IsolatedAsyncioTestCase):
    def test_fields_only(self):
        fields = anc_analysis_text(REPORT)
        for private in ("Priya", "Example", "HOSP-123456", "9876543210", "Patient", "UHID"):
            self.assertNotIn(private, fields)
        self.assertIn("ANC 3.3 x10^9/l", fields)
        self.assertIn("WBC 6000.0 cells/ul", fields)
        self.assertIn("Neutrophils 55.0%", fields)
        self.assertEqual(calculated_anc(REPORT), 3300)
        self.assertEqual(validated_anc(REPORT, {"anc_value": 3.3, "anc_unit": "x10^9/l"}), 3300)

    async def test_request_excludes_original_text(self):
        response = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": '{"is_cbc":true,"readable":true,"anc_value":3.3,"anc_unit":"x10^9/l"}'}}]
        })
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = response
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test"}), \
             patch("report_processor.select_cbc_pdf_pages", return_value=b""), \
             patch("report_processor.extract_ocr_text", return_value=REPORT), \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            result = await _analyze_document(b"", "application/pdf")
        message = client.post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertNotIn("Priya", message)
        self.assertNotIn("HOSP-123456", message)
        self.assertNotIn("9876543210", message)
        self.assertEqual(result["anc_per_microliter"], 3300)

    def test_separate_bands_do_not_enable_calculation(self):
        report = "WBC 6.0 x10^9/L\nNeutrophils 55%\nBands 4%"
        self.assertIsNone(calculated_anc(report))
        self.assertNotIn("WBC 6000", anc_analysis_text(report))

    def test_cells_cumm_differential_calculates_anc(self):
        report = "Haemoglobin 12.0 gm%\nTotal Leukocyte Count 5300 CELLS/CUMM\nNeutrophils 57 %"
        self.assertEqual(calculated_anc(report), 3021)
        self.assertIn("WBC 5300.0 cells/ul", anc_analysis_text(report))
        self.assertIsNone(calculated_anc(report + "\nBands 4 %"))

    async def test_vision_percentage_report_produces_reviewable_calculated_anc(self):
        report = "Haemoglobin 12.0 gm%\nTotal Leukocyte Count 5300 CELLS/CUMM\nNeutrophils 57 %"
        response = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": '{"is_cbc":true,"readable":true,"anc_value":null,"anc_unit":null}'}}]
        })
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = response
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test", "OCR_VISION_FALLBACK": "true", "OPENROUTER_VISION_MODEL": "vision/test"}), \
             patch("report_processor.extract_ocr_text", return_value=""), \
             patch("report_processor._vision_transcription", new_callable=AsyncMock, return_value=report), \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            prepared = await process_medical_report(b"image", "image/png", "report.png")
        self.assertEqual(prepared["anc_extraction"]["anc_value"], 3021)
        self.assertEqual(prepared["anc_extraction"]["source"], "vision_calculated")
        self.assertTrue(prepared["review_required"])

    async def test_conflicting_reported_anc_is_not_replaced_by_calculation(self):
        report = "WBC 5300 CELLS/CUMM\nNeutrophils 57%\nANC 1000 cells/ul\nHemoglobin 12"
        response = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": '{"is_cbc":true,"readable":true,"anc_value":1000,"anc_unit":"cells/ul"}'}}]
        })
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = response
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test"}), \
             patch("report_processor.extract_ocr_text", return_value=report), \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            result = await _analyze_document(b"image", "image/png")
        self.assertIsNone(result["anc_per_microliter"])

    async def test_vision_fallback_marks_result_for_review(self):
        response = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": '{"is_cbc":true,"readable":true,"anc_value":3.3,"anc_unit":"x10^9/l"}'}}]
        })
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = response
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test", "OCR_VISION_FALLBACK": "true", "OPENROUTER_VISION_MODEL": "vision/test"}), \
             patch("report_processor.extract_ocr_text", return_value="unreadable"), \
             patch("report_processor._vision_transcription", new_callable=AsyncMock, return_value=REPORT) as vision, \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            prepared = await process_medical_report(b"image", "image/png", "report.png")
        result = {"review_required": prepared["review_required"], "anc_source": prepared["anc_extraction"]["source"]}
        vision.assert_awaited_once()
        self.assertTrue(result["review_required"])
        self.assertEqual(result["anc_source"], "vision_reported")
        recommendation = get_recommendation(prepared)
        self.assertEqual(recommendation["recommendation"], "ROUTINE_FOLLOW_UP")
        self.assertEqual(recommendation["severity"], "low")
        self.assertTrue(recommendation["review_required"])

    def test_vision_recommendation_uses_anc_ranges(self):
        for value, recommendation, severity in [
            (499, "DOCTOR_VISIT", "critical"), (500, "DOCTOR_VISIT", "high"),
            (1000, "DOCTOR_VISIT", "moderate"), (1500, "ROUTINE_FOLLOW_UP", "low"),
            (3021, "ROUTINE_FOLLOW_UP", "low"), (9000, "DOCTOR_VISIT", "moderate"),
        ]:
            with self.subTest(value=value):
                result = get_recommendation({"review_required": True, "anc_extraction": {
                    "anc_value": value, "anc_unit": "cells/µL", "source": "vision_calculated"}})
                self.assertEqual(result["recommendation"], recommendation)
                self.assertEqual(result["severity"], severity)

    async def test_vision_disabled_or_insufficient(self):
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test", "OCR_VISION_FALLBACK": "false"}), \
             patch("report_processor.extract_ocr_text", return_value=""), \
             patch("report_processor._vision_transcription", new_callable=AsyncMock) as vision:
            with self.assertRaises(ReportInputError):
                await _analyze_document(b"image", "image/png")
            vision.assert_not_awaited()
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test", "OCR_VISION_FALLBACK": "true", "OPENROUTER_VISION_MODEL": "vision/test"}), \
             patch("report_processor.extract_ocr_text", return_value=""), \
             patch("report_processor._vision_transcription", new_callable=AsyncMock, return_value="unreadable"):
            with self.assertRaises(ReportInputError):
                await _analyze_document(b"image", "image/png")

    async def test_vision_request_uses_image_and_rejects_truncation(self):
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"finish_reason": "length", "message": {"content": "partial"}}]})
        with patch("report_processor.vision_page_images", return_value=[b"png"]), \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            with self.assertRaises(ReportServiceError):
                await _vision_transcription(b"image", "image/png", "test", "vision/test")
        content = client.post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertEqual(content[1]["image_url"]["url"], "data:image/png;base64,cG5n")

    async def test_vision_debug_text_is_opt_in(self):
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": "ANC 3.3 x10^9/L"}}]})
        with patch("report_processor.vision_page_images", return_value=[b"png"]), \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            with patch.dict("os.environ", {"OCR_VISION_DEBUG_TEXT": "false"}), self.assertNoLogs("uvicorn.error", level="WARNING"):
                await _vision_transcription(b"image", "image/png", "test", "vision/test")
            with patch.dict("os.environ", {"OCR_VISION_DEBUG_TEXT": "true"}), self.assertLogs("uvicorn.error", level="WARNING") as logs:
                await _vision_transcription(b"image", "image/png", "test", "vision/test")
        self.assertIn("ANC 3.3 x10^9/L", logs.output[0])

    def test_vision_page_rendering(self):
        import pymupdf
        buffer = io.BytesIO()
        Image.new("RGB", (3000, 1000), "white").save(buffer, format="JPEG")
        pages = vision_page_images(buffer.getvalue(), "image/jpeg")
        with Image.open(io.BytesIO(pages[0])) as image:
            self.assertEqual(image.format, "PNG")
            self.assertLessEqual(max(image.size), 2200)
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page()
            pdf = doc.tobytes()
        self.assertEqual(len(vision_page_images(pdf, "application/pdf")), 2)

    def test_long_pdf_selects_only_cbc_pages(self):
        import pymupdf
        with pymupdf.open() as doc:
            for index in range(14):
                page = doc.new_page()
                page.insert_text((72, 72), "WBC 5300 cells/cumm\nNeutrophils 57%" if index == 6 else "Other laboratory results")
            original = doc.tobytes()
        selected = select_cbc_pdf_pages(original)
        with pymupdf.open(stream=selected, filetype="pdf") as doc:
            self.assertEqual(len(doc), 1)
            self.assertIn("Neutrophils", doc[0].get_text())

    def test_long_scanned_pdf_uses_local_preview(self):
        import pymupdf
        with pymupdf.open() as doc:
            for _ in range(11):
                doc.new_page()
            original = doc.tobytes()
        results = [subprocess.CompletedProcess([], 0, stdout=b"Other results") for _ in range(11)]
        results[3] = subprocess.CompletedProcess([], 0, stdout=b"WBC 5300 cells/cumm\nNeutrophils 57%")
        with patch("local_report_processor.subprocess.run", side_effect=results):
            selected = select_cbc_pdf_pages(original)
        with pymupdf.open(stream=selected, filetype="pdf") as doc:
            self.assertEqual(len(doc), 1)
        with patch("local_report_processor.subprocess.run", return_value=results[0]):
            with self.assertRaisesRegex(LocalInputError, "No CBC page"):
                select_cbc_pdf_pages(original)

    def test_mixed_short_pdf_selects_scanned_cbc_page(self):
        import pymupdf
        with pymupdf.open() as doc:
            for _ in range(6):
                page = doc.new_page()
                page.insert_text((72, 72), "Unrelated chemistry report with embedded text")
            doc.new_page()
            original = doc.tobytes()
        preview = subprocess.CompletedProcess([], 0, stdout=b"WBC 5300 cells/cumm\nNeutrophils 57%")
        with patch("local_report_processor.subprocess.run", return_value=preview) as ocr:
            selected = select_cbc_pdf_pages(original)
        self.assertEqual(ocr.call_count, 1)
        with pymupdf.open(stream=selected, filetype="pdf") as doc:
            self.assertEqual(len(doc), 1)

    async def test_large_local_text_uses_compact_fields(self):
        response = httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": '{"is_cbc":true,"readable":true,"anc_value":3.3,"anc_unit":"x10^9/l"}'}}]
        })
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = response
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test", "OCR_VISION_FALLBACK": "false"}), \
             patch("report_processor.extract_ocr_text", return_value=REPORT + "\nUnrelated text" * 2000), \
             patch("report_processor.httpx.AsyncClient", return_value=client):
            result = await _analyze_document(b"image", "image/png")
        self.assertEqual(result["anc_per_microliter"], 3300)
        self.assertNotIn("Unrelated text", client.post.call_args.kwargs["json"]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
