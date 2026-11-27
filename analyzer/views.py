from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .sample_resume import (
    SAMPLE_JOB_DESCRIPTION,
    SAMPLE_RESUME_FILENAME,
    SAMPLE_RESUME_TEXT,
)
from .services import (
    AIConfigurationError,
    PDFValidationError,
    QuotaExceededError,
    RateLimitExceededError,
    ResumeAnalyzerError,
    analyze_resume_with_gemini,
    consume_analysis_quota,
    get_client_ip,
    get_remaining_analyses,
    refund_analysis_quota,
    validate_and_extract_pdf_text,
)


def _score_presentation(score: int) -> dict[str, str]:
    if score >= 80:
        return {
            "label": "Strong Match",
            "badge_classes": "bg-emerald-50 text-emerald-700 border-emerald-200",
            "stroke_color": "#10b981",
            "text_color": "text-emerald-600",
        }
    if score >= 60:
        return {
            "label": "Solid Foundation",
            "badge_classes": "bg-amber-50 text-amber-700 border-amber-200",
            "stroke_color": "#f59e0b",
            "text_color": "text-amber-600",
        }
    return {
        "label": "Needs Improvement",
        "badge_classes": "bg-rose-50 text-rose-700 border-rose-200",
        "stroke_color": "#f43f5e",
        "text_color": "text-rose-600",
    }


def _base_context(request: HttpRequest) -> dict[str, object]:
    client_ip = get_client_ip(request)
    daily_limit = getattr(settings, "DAILY_ANALYSIS_LIMIT", 5)
    max_mb = getattr(settings, "MAX_UPLOAD_SIZE_BYTES", 5 * 1024 * 1024) // (1024 * 1024)
    return {
        "remaining_analyses": get_remaining_analyses(client_ip, limit=daily_limit),
        "daily_limit": daily_limit,
        "max_file_mb": max_mb,
    }


def _render_error(
    request: HttpRequest,
    message: str,
    *,
    status: int = 400,
    job_description: str = "",
) -> HttpResponse:
    context = _base_context(request)
    context.update(
        {
            "error_message": message,
            "job_description": job_description,
        }
    )
    return render(request, "analyzer/index.html", context, status=status)


@require_GET
def index(request: HttpRequest) -> HttpResponse:
    return render(request, "analyzer/index.html", _base_context(request))


@require_http_methods(["GET", "POST"])
def analyze(request: HttpRequest) -> HttpResponse:
    if request.method == "GET":
        return redirect("analyzer:index")

    is_demo = request.POST.get("mode") == "demo"
    job_description = request.POST.get("job_description", "").strip()

    if is_demo:
        filename = SAMPLE_RESUME_FILENAME
        resume_text = SAMPLE_RESUME_TEXT
        if not job_description:
            job_description = SAMPLE_JOB_DESCRIPTION
    else:
        uploaded_file = request.FILES.get("resume")
        if uploaded_file is None:
            return _render_error(
                request,
                "Please select or drop a PDF resume before clicking Analyze.",
                status=400,
                job_description=job_description,
            )

        filename = uploaded_file.name or "resume.pdf"
        max_bytes = getattr(settings, "MAX_UPLOAD_SIZE_BYTES", 5 * 1024 * 1024)
        if uploaded_file.size and uploaded_file.size > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            return _render_error(
                request,
                f"File exceeds the {max_mb} MB size limit. Please upload a smaller PDF.",
                status=400,
                job_description=job_description,
            )

        # Read strictly into memory and do not persist to disk.
        file_bytes = uploaded_file.read()
        try:
            resume_text = validate_and_extract_pdf_text(file_bytes, max_size_bytes=max_bytes)
        except PDFValidationError as exc:
            return _render_error(
                request,
                str(exc),
                status=400,
                job_description=job_description,
            )

    client_ip = get_client_ip(request)
    try:
        remaining = consume_analysis_quota(client_ip)
    except RateLimitExceededError as exc:
        return _render_error(
            request,
            str(exc),
            status=429,
            job_description=job_description,
        )

    try:
        analysis = analyze_resume_with_gemini(resume_text, job_description)
    except QuotaExceededError as exc:
        refund_analysis_quota(client_ip)
        return _render_error(
            request,
            str(exc),
            status=429,
            job_description=job_description,
        )
    except AIConfigurationError as exc:
        refund_analysis_quota(client_ip)
        return _render_error(
            request,
            str(exc),
            status=503,
            job_description=job_description,
        )
    except ResumeAnalyzerError as exc:
        refund_analysis_quota(client_ip)
        return _render_error(
            request,
            str(exc),
            status=502,
            job_description=job_description,
        )

    context = {
        "analysis": analysis,
        "score_meta": _score_presentation(analysis["overall_score"]),
        "filename": filename,
        "is_demo": is_demo,
        "has_job_description": bool(job_description),
        "remaining_analyses": remaining,
        "daily_limit": getattr(settings, "DAILY_ANALYSIS_LIMIT", 5),
    }
    return render(request, "analyzer/results.html", context)


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})
