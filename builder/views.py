"""Views: HTML pages for the test UI + a JSON API for service integration.

The JSON API endpoints are CSRF-exempt so a companion Django/Node backend can
call them server-to-server. The HTML builder page also talks to the same JSON
endpoints from the browser.
"""
import json

from django.http import (
    HttpResponse,
    HttpResponseNotAllowed,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.csrf import csrf_exempt

from .models import FormTemplate, Submission
from .pdf_utils import extract_answers, generate_pdf
from .schema import PATTERN_PRESETS, QUESTION_TYPES, SchemaError, normalize_schema
from .validation import validate_answers


# --------------------------------------------------------------------------- #
#  Helpers
# --------------------------------------------------------------------------- #
def _form_to_dict(form):
    return {
        "id": form.pk,
        "title": form.title,
        "description": form.description,
        "schema": form.schema,
        "question_count": form.question_count,
        "created_at": form.created_at.isoformat(),
        "updated_at": form.updated_at.isoformat(),
    }


def _parse_json_body(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError) as exc:
        raise SchemaError(f"Invalid JSON: {exc}")


def _save_form_from_payload(payload, form=None):
    """Create/update a FormTemplate from a request payload dict."""
    schema = normalize_schema(payload.get("schema", payload))
    if form is None:
        form = FormTemplate()
    form.title = str(payload.get("title", "") or "Untitled form").strip() or "Untitled form"
    form.description = str(payload.get("description", "") or "").strip()
    form.schema = schema
    form.save()
    return form


def _pdf_response(form):
    pdf_bytes = generate_pdf(form)
    filename = (slugify(form.title) or "form") + ".pdf"
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp["Content-Length"] = str(len(pdf_bytes))
    return resp


def _process_upload(form, file_obj):
    """Extract + validate one uploaded PDF; returns a saved Submission."""
    pdf_bytes = file_obj.read()
    answers = extract_answers(pdf_bytes, form)
    errors, cleaned = validate_answers(form.schema, answers)
    submission = Submission.objects.create(
        form=form,
        data=cleaned,
        errors=errors,
        is_valid=not errors,
    )
    file_obj.seek(0)
    submission.uploaded_file.save(file_obj.name, file_obj, save=True)
    return submission


def _answers_table(form, data):
    """Build a display-friendly list of (label, type, value) rows."""
    rows = []
    for q in form.schema.get("questions", []):
        value = data.get(q["id"], "")
        if isinstance(value, list):
            value = ", ".join(value)
        rows.append({
            "label": q["label"],
            "type": QUESTION_TYPES.get(q["type"], q["type"]),
            "value": value,
            "required": q.get("required", False),
        })
    return rows


# --------------------------------------------------------------------------- #
#  HTML pages
# --------------------------------------------------------------------------- #
def index(request):
    forms = FormTemplate.objects.all()
    return render(request, "builder/index.html", {"forms": forms})


def build(request, pk=None):
    form = get_object_or_404(FormTemplate, pk=pk) if pk else None
    context = {
        "form": form,
        "form_json": json.dumps(_form_to_dict(form)) if form else "null",
        "question_types": QUESTION_TYPES,
        "pattern_presets": json.dumps(PATTERN_PRESETS),
    }
    return render(request, "builder/build.html", context)


def form_detail(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    submissions = form.submissions.all()[:50]
    return render(request, "builder/detail.html", {
        "form": form,
        "submissions": submissions,
        "questions": form.schema.get("questions", []),
        "type_labels": QUESTION_TYPES,
    })


def download_pdf(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    return _pdf_response(form)


def upload(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    file_obj = request.FILES.get("file")
    if not file_obj:
        return render(request, "builder/detail.html", {
            "form": form,
            "submissions": form.submissions.all()[:50],
            "questions": form.schema.get("questions", []),
            "type_labels": QUESTION_TYPES,
            "upload_error": "Please choose a filled PDF to upload.",
        })
    submission = _process_upload(form, file_obj)
    return redirect(reverse("builder:submission_detail", args=[submission.pk]))


def submission_detail(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    rows = _answers_table(submission.form, submission.data)
    return render(request, "builder/submission.html", {
        "submission": submission,
        "form": submission.form,
        "rows": rows,
        "json_data": json.dumps(_submission_to_dict(submission), indent=2),
    })


def delete_form(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    form.delete()
    return redirect(reverse("builder:index"))


# --------------------------------------------------------------------------- #
#  JSON API
# --------------------------------------------------------------------------- #
@csrf_exempt
def api_forms(request):
    if request.method == "GET":
        return JsonResponse(
            {"forms": [_form_to_dict(f) for f in FormTemplate.objects.all()]}
        )
    if request.method == "POST":
        try:
            payload = _parse_json_body(request)
            form = _save_form_from_payload(payload)
        except SchemaError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        return JsonResponse(_form_to_dict(form), status=201)
    return HttpResponseNotAllowed(["GET", "POST"])


@csrf_exempt
def api_form_detail(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    if request.method == "GET":
        return JsonResponse(_form_to_dict(form))
    if request.method in ("PUT", "POST"):
        try:
            payload = _parse_json_body(request)
            form = _save_form_from_payload(payload, form=form)
        except SchemaError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        return JsonResponse(_form_to_dict(form))
    if request.method == "DELETE":
        form.delete()
        return JsonResponse({"deleted": True})
    return HttpResponseNotAllowed(["GET", "PUT", "POST", "DELETE"])


@csrf_exempt
def api_form_pdf(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    return _pdf_response(form)


@csrf_exempt
def api_form_submit(request, pk):
    form = get_object_or_404(FormTemplate, pk=pk)
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    file_obj = request.FILES.get("file")
    if not file_obj:
        return JsonResponse({"error": "No 'file' provided."}, status=400)
    submission = _process_upload(form, file_obj)
    return JsonResponse(_submission_to_dict(submission), status=201)


@csrf_exempt
def api_submission(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    return JsonResponse(_submission_to_dict(submission))


def _submission_to_dict(submission):
    return {
        "id": submission.pk,
        "form_id": submission.form_id,
        "is_valid": submission.is_valid,
        "errors": submission.errors,
        "data": submission.data,
        "created_at": submission.created_at.isoformat(),
    }
