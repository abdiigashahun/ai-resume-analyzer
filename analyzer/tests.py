from __future__ import annotations

import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from .services import (
    AIConfigurationError,
    AIServiceError,
    EmptyPDFError,
    FileTooLargeError,
    InvalidPDFError,
    QuotaExceededError,
    RateLimitExceededError,
    ResumeAnalysisSchema,
    ScannedPDFError,
    analyze_resume_with_gemini,
    consume_analysis_quota,
    get_remaining_analyses,
    parse_and_validate_analysis,
    refund_analysis_quota,
    validate_and_extract_pdf_text,
)


def _build_text_pdf(text: str) -> bytes:
    """Create a valid single-page in-memory PDF containing selectable text."""
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content_bytes = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        (
            f"5 0 obj << /Length {len(content_bytes)} >> stream\n".encode("latin-1")
            + content_bytes
            + b"\nendstream endobj\n"
        ),
    ]

    buffer = io.BytesIO()
    buffer.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buffer.tell())
        buffer.write(obj)

    xref_pos = buffer.tell()
    buffer.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buffer.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.write(f"{offset:010d} 00000 n \n".encode("latin-1"))

    buffer.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return buffer.getvalue()


def _build_blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_image_only_pdf() -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)

    img_stream = DecodedStreamObject()
    img_stream.set_data(b"\x00\xff\x00")
    img_stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    img_ref = writer._add_object(img_stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): img_ref})}
    )

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


SAMPLE_ANALYSIS_PAYLOAD = {
    "overall_score": 84,
    "summary": "Strong backend engineering resume with clear Python and Django fundamentals. Adding measurable metrics will push it higher.",
    "strengths": [
        "Clear backend specialization in Python, Django, and PostgreSQL.",
        "Includes production deployment experience with Docker.",
    ],
    "weaknesses": [
        "Bullet points describe responsibilities rather than quantified impact.",
        "Missing observability and caching keywords from the target role.",
    ],
    "missing_keywords": ["Redis", "Celery", "CI/CD"],
    "ats_tips": [
        "Use standard section headings such as Experience, Projects, and Skills.",
        "Spell out acronyms once alongside their shorthand.",
    ],
    "bullet_suggestions": [
        {
            "original": "Helped improve database performance on slow queries.",
            "improved": "Optimized slow PostgreSQL queries with composite indexes, reducing p95 API latency by 38%.",
            "reason": "Replaces vague phrasing with a concrete technique and measurable performance result.",
        }
    ],
}


class PDFValidationTests(TestCase):
    def test_extracts_text_from_valid_pdf(self):
        resume_line = (
            "Jordan Lee Senior Python Django Engineer with 5 years building REST APIs and PostgreSQL systems."
        )
        pdf_bytes = _build_text_pdf(resume_line)
        extracted = validate_and_extract_pdf_text(pdf_bytes)
        self.assertIn("Jordan Lee", extracted)
        self.assertIn("PostgreSQL", extracted)

    def test_rejects_empty_bytes(self):
        with self.assertRaises(EmptyPDFError):
            validate_and_extract_pdf_text(b"")

    def test_rejects_oversized_file(self):
        oversized = b"%PDF-1.4\n" + (b"a" * (5 * 1024 * 1024 + 10))
        with self.assertRaises(FileTooLargeError):
            validate_and_extract_pdf_text(oversized)

    def test_rejects_non_pdf_content_even_with_pdf_name(self):
        with self.assertRaises(InvalidPDFError):
            validate_and_extract_pdf_text(b"<html><body>Not a PDF</body></html>")

    def test_rejects_corrupted_pdf(self):
        with self.assertRaises(InvalidPDFError):
            validate_and_extract_pdf_text(b"%PDF-1.4\ncorrupted-binary-stream")

    def test_rejects_blank_pdf_with_no_text(self):
        blank_pdf = _build_blank_pdf()
        with self.assertRaises(EmptyPDFError):
            validate_and_extract_pdf_text(blank_pdf)

    def test_rejects_image_only_pdf_as_scanned(self):
        scanned_pdf = _build_image_only_pdf()
        with self.assertRaises(ScannedPDFError):
            validate_and_extract_pdf_text(scanned_pdf)


class AnalysisParsingTests(TestCase):
    def test_parses_valid_dict_payload(self):
        result = parse_and_validate_analysis(SAMPLE_ANALYSIS_PAYLOAD)
        self.assertEqual(result["overall_score"], 84)
        self.assertEqual(len(result["strengths"]), 2)
        self.assertEqual(result["missing_keywords"], ["Redis", "Celery", "CI/CD"])

    def test_parses_json_string_with_markdown_fences(self):
        fenced = f"```json\n{json.dumps(SAMPLE_ANALYSIS_PAYLOAD)}\n```"
        result = parse_and_validate_analysis(fenced)
        self.assertEqual(result["overall_score"], 84)

    def test_parses_pydantic_schema_instance(self):
        schema_obj = ResumeAnalysisSchema.model_validate(SAMPLE_ANALYSIS_PAYLOAD)
        result = parse_and_validate_analysis(schema_obj)
        self.assertEqual(result["overall_score"], 84)

    def test_deduplicates_keywords_and_trims_whitespace(self):
        payload = {
            **SAMPLE_ANALYSIS_PAYLOAD,
            "missing_keywords": ["  Redis ", "redis", "Celery", " "],
        }
        result = parse_and_validate_analysis(payload)
        self.assertEqual(result["missing_keywords"], ["Redis", "Celery"])

    def test_rejects_out_of_range_score(self):
        invalid = {**SAMPLE_ANALYSIS_PAYLOAD, "overall_score": 120}
        with self.assertRaises(AIServiceError):
            parse_and_validate_analysis(invalid)

    def test_rejects_missing_required_fields(self):
        with self.assertRaises(AIServiceError):
            parse_and_validate_analysis({"overall_score": 70})

    def test_rejects_invalid_json_string(self):
        with self.assertRaises(AIServiceError):
            parse_and_validate_analysis("{not valid json")


class GeminiServiceTests(TestCase):
    def test_missing_api_key_raises_configuration_error(self):
        with self.assertRaises(AIConfigurationError):
            analyze_resume_with_gemini("Some resume text", api_key="")

    def test_uses_parsed_response_when_available(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            parsed=ResumeAnalysisSchema.model_validate(SAMPLE_ANALYSIS_PAYLOAD),
            text=None,
        )
        result = analyze_resume_with_gemini(
            "Experienced backend engineer.",
            "Looking for Django developer.",
            api_key="test-key",
            client=mock_client,
        )
        self.assertEqual(result["overall_score"], 84)
        mock_client.models.generate_content.assert_called_once()

    def test_falls_back_to_response_text(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            parsed=None,
            text=json.dumps(SAMPLE_ANALYSIS_PAYLOAD),
        )
        result = analyze_resume_with_gemini(
            "Experienced backend engineer.",
            api_key="test-key",
            client=mock_client,
        )
        self.assertEqual(result["overall_score"], 84)

    def test_quota_exception_maps_to_quota_exceeded_error(self):
        class FakeQuotaError(Exception):
            code = 429
            status = "RESOURCE_EXHAUSTED"

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = FakeQuotaError("Quota exceeded")
        with self.assertRaises(QuotaExceededError):
            analyze_resume_with_gemini("Resume text", api_key="test-key", client=mock_client)

    def test_transient_503_maps_to_friendly_ai_service_error(self):
        class FakeUnavailableError(Exception):
            code = 503
            status = "UNAVAILABLE"

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = FakeUnavailableError("High demand")
        with self.assertRaisesMessage(AIServiceError, "high demand"):
            analyze_resume_with_gemini("Resume text", api_key="test-key", client=mock_client)

    @patch("analyzer.services.genai.Client")
    def test_client_configured_with_v1beta_http_options(self, mock_client_cls):
        mock_instance = mock_client_cls.return_value
        mock_instance.models.generate_content.return_value = SimpleNamespace(
            parsed=ResumeAnalysisSchema.model_validate(SAMPLE_ANALYSIS_PAYLOAD),
            text=None,
        )
        analyze_resume_with_gemini("Resume text", api_key="test-key")
        _, kwargs = mock_client_cls.call_args
        self.assertEqual(kwargs["api_key"], "test-key")
        self.assertEqual(kwargs["http_options"].api_version, "v1beta")


class RateLimitTests(TestCase):
    def test_enforces_daily_limit_per_ip_and_supports_refund(self):
        ip_a = "203.0.113.10"
        ip_b = "203.0.113.11"

        self.assertEqual(get_remaining_analyses(ip_a, limit=2), 2)
        self.assertEqual(consume_analysis_quota(ip_a, limit=2), 1)
        self.assertEqual(consume_analysis_quota(ip_a, limit=2), 0)

        with self.assertRaises(RateLimitExceededError):
            consume_analysis_quota(ip_a, limit=2)

        # Different IP still has full quota
        self.assertEqual(get_remaining_analyses(ip_b, limit=2), 2)

        # Refunding restores 1 unit
        refund_analysis_quota(ip_a)
        self.assertEqual(get_remaining_analyses(ip_a, limit=2), 1)


@override_settings(DAILY_ANALYSIS_LIMIT=5)
class AnalyzerViewTests(TestCase):
    def test_index_renders_successfully(self):
        response = self.client.get(reverse("analyzer:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "AI Resume Analyzer")
        self.assertContains(response, "5/5 left today")

    def test_analyze_get_redirects_to_index(self):
        response = self.client.get(reverse("analyzer:analyze"))
        self.assertRedirects(response, reverse("analyzer:index"))

    def test_health_endpoint(self):
        response = self.client.get(reverse("analyzer:health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_rejects_missing_file(self):
        response = self.client.post(reverse("analyzer:analyze"), data={})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Please select or drop a PDF resume", status_code=400)

    def test_rejects_fake_pdf_without_consuming_quota(self):
        fake_pdf = SimpleUploadedFile("resume.pdf", b"not-actually-a-pdf", content_type="application/pdf")
        response = self.client.post(reverse("analyzer:analyze"), data={"resume": fake_pdf})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Invalid file content", status_code=400)
        self.assertEqual(get_remaining_analyses("127.0.0.1", limit=5), 5)

    @patch("analyzer.views.analyze_resume_with_gemini", return_value=SAMPLE_ANALYSIS_PAYLOAD)
    def test_valid_pdf_upload_renders_results(self, mock_analyze):
        pdf_bytes = _build_text_pdf(
            "Taylor Morgan Senior Backend Engineer Python Django PostgreSQL Docker Kubernetes"
        )
        upload = SimpleUploadedFile("taylor_resume.pdf", pdf_bytes, content_type="application/pdf")

        response = self.client.post(
            reverse("analyzer:analyze"),
            data={"resume": upload, "job_description": "Looking for Python Django developer"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "84")
        self.assertContains(response, "taylor_resume.pdf")
        self.assertContains(response, "Redis")
        mock_analyze.assert_called_once()
        self.assertEqual(get_remaining_analyses("127.0.0.1", limit=5), 4)

    @patch("analyzer.views.analyze_resume_with_gemini", return_value=SAMPLE_ANALYSIS_PAYLOAD)
    def test_demo_mode_analyzes_sample_resume(self, mock_analyze):
        response = self.client.post(reverse("analyzer:analyze"), data={"mode": "demo"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Demo Sample")
        self.assertContains(response, "84")
        mock_analyze.assert_called_once()

    @patch(
        "analyzer.views.analyze_resume_with_gemini",
        side_effect=QuotaExceededError("Quota exhausted"),
    )
    def test_gemini_quota_error_returns_429_and_refunds_user_quota(self, _mock_analyze):
        response = self.client.post(reverse("analyzer:analyze"), data={"mode": "demo"})
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Quota exhausted", status_code=429)
        self.assertEqual(get_remaining_analyses("127.0.0.1", limit=5), 5)
