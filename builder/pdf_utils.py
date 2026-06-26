"""Fillable-PDF generation and extraction.

Generation is two-phase:

1. **reportlab** lays out the form and creates the AcroForm widgets
   (text fields, checkboxes, radio groups, dropdowns).
2. **pypdf** post-processes the file to inject validation behaviour that
   reportlab doesn't expose: per-field ``/AA /V`` (validate) JavaScript for
   pattern / numeric-range checks, and document-level ``WillPrint`` /
   ``WillSave`` JavaScript that warns about empty required fields.

The embedded JavaScript only runs in Adobe Acrobat / Reader; browser viewers
ignore it. That is fine — :func:`builder.validation.validate_answers` re-checks
everything server-side on upload, which is the authoritative guarantee.
"""
import io
import json

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from .schema import field_name, option_export_value

# ---- layout constants -------------------------------------------------------
PAGE_W, PAGE_H = letter
MARGIN_X = 54
MARGIN_TOP = 54
MARGIN_BOTTOM = 54
LABEL_FONT = "Helvetica-Bold"
LABEL_SIZE = 11
HELP_FONT = "Helvetica-Oblique"
HELP_SIZE = 8.5
FIELD_FONT = "Helvetica"
FIELD_SIZE = 11
LINE_GAP = 15
FIELD_H = 20
OPTION_H = 22
LONG_TEXT_H = 56
ACCENT = HexColor("#2563eb")
INK = HexColor("#1f2937")
MUTED = HexColor("#6b7280")
BORDER = HexColor("#9ca3af")
CONTENT_W = PAGE_W - 2 * MARGIN_X

# Placeholder used as a dropdown's default (reportlab rejects an empty value).
DROPDOWN_PLACEHOLDER = "__SELECT__"
DROPDOWN_PLACEHOLDER_LABEL = "-- select --"


def _wrap(text, font, size, max_width):
    """Greedy word-wrap returning a list of lines."""
    words = text.split()
    if not words:
        return [""]
    lines, current = [], words[0]
    for word in words[1:]:
        trial = current + " " + word
        if stringWidth(trial, font, size) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


class _Layout:
    """Top-down cursor over one or more pages of a reportlab canvas."""

    def __init__(self, c):
        self.c = c
        self.y = PAGE_H - MARGIN_TOP

    def need(self, height):
        """Ensure ``height`` points are available; start a new page if not."""
        if self.y - height < MARGIN_BOTTOM:
            self.c.showPage()
            self.y = PAGE_H - MARGIN_TOP

    def text(self, s, font, size, color, indent=0, gap=LINE_GAP):
        for line in _wrap(s, font, size, CONTENT_W - indent):
            self.need(gap)
            self.c.setFont(font, size)
            self.c.setFillColor(color)
            self.c.drawString(MARGIN_X + indent, self.y - size, line)
            self.y -= gap

    def space(self, h):
        self.y -= h


def _draw_header(layout, form):
    c = layout.c
    layout.text(form.title or "Untitled form", "Helvetica-Bold", 19, INK, gap=24)
    if form.description:
        layout.text(form.description, "Helvetica", 10.5, MUTED, gap=14)
    layout.space(6)
    # divider
    layout.need(2)
    c.setStrokeColor(ACCENT)
    c.setLineWidth(2)
    c.line(MARGIN_X, layout.y, PAGE_W - MARGIN_X, layout.y)
    layout.space(14)


def generate_pdf(form) -> bytes:
    """Return the bytes of a fillable PDF for ``form`` (a FormTemplate)."""
    schema = form.schema or {}
    questions = schema.get("questions", [])

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle(form.title or "Form")
    form_field = c.acroForm

    layout = _Layout(c)
    _draw_header(layout, form)

    # Metadata gathered for the pypdf post-processing phase.
    validate_fields = []   # per-field validate JS specs
    required_groups = []   # doc-level required checks

    for idx, q in enumerate(questions, start=1):
        fname = field_name(q["id"])
        _render_question(layout, form_field, idx, q, fname,
                         validate_fields, required_groups)

    c.showPage()
    c.save()
    buf.seek(0)

    return _post_process(buf.getvalue(), validate_fields, required_groups)


def _label_block(layout, idx, q):
    """Draw the question number + label (with * if required) and help text."""
    star = "  *" if q.get("required") else ""
    label = f"{idx}. {q['label']}{star}"
    # Draw label; the asterisk part we colour by drawing label then star.
    layout.need(LINE_GAP)
    lines = _wrap(label, LABEL_FONT, LABEL_SIZE, CONTENT_W)
    for line in lines:
        layout.need(LINE_GAP)
        layout.c.setFont(LABEL_FONT, LABEL_SIZE)
        layout.c.setFillColor(INK)
        layout.c.drawString(MARGIN_X, layout.y - LABEL_SIZE, line)
        layout.y -= LINE_GAP
    if q.get("required"):
        # small red 'required' hint
        layout.c.setFont(HELP_FONT, HELP_SIZE)
        layout.c.setFillColor(HexColor("#dc2626"))
        layout.c.drawString(MARGIN_X, layout.y - HELP_SIZE, "required")
        layout.y -= 12
    if q.get("help"):
        layout.text(q["help"], HELP_FONT, HELP_SIZE, MUTED, gap=12)


def _tooltip_for(q):
    bits = []
    if q.get("required"):
        bits.append("Required.")
    if q.get("pattern_label"):
        bits.append(f"Format: {q['pattern_label']}.")
    if q.get("min_length"):
        bits.append(f"Min length {q['min_length']}.")
    if q.get("max_length"):
        bits.append(f"Max length {q['max_length']}.")
    if q.get("min") is not None:
        bits.append(f"Min {q['min']}.")
    if q.get("max") is not None:
        bits.append(f"Max {q['max']}.")
    return " ".join(bits)


def _render_question(layout, form_field, idx, q, fname,
                    validate_fields, required_groups):
    qtype = q["type"]
    _label_block(layout, idx, q)
    tooltip = _tooltip_for(q)

    if qtype in ("short_text", "long_text", "number", "date"):
        height = LONG_TEXT_H if qtype == "long_text" else FIELD_H
        flags = "required" if q.get("required") else ""
        if qtype == "long_text":
            flags = (flags + " multiline").strip()
        layout.need(height + 6)
        y = layout.y - height
        form_field.textfield(
            name=fname,
            tooltip=tooltip,
            x=MARGIN_X, y=y, width=CONTENT_W, height=height,
            borderStyle="inset", borderColor=BORDER, borderWidth=1,
            forceBorder=True, fontName=FIELD_FONT, fontSize=FIELD_SIZE,
            fieldFlags=flags or "doNotScroll",
            maxlen=q.get("max_length") or None,
        )
        layout.y = y - 10
        if qtype in ("number", "date") or q.get("pattern"):
            validate_fields.append({
                "name": fname, "type": qtype,
                "pattern": q.get("pattern", ""),
                "pattern_label": q.get("pattern_label", ""),
                "min": q.get("min"), "max": q.get("max"),
                "label": q["label"],
            })
        if q.get("required"):
            required_groups.append({"label": q["label"], "names": [fname]})

    elif qtype == "dropdown":
        layout.need(FIELD_H + 6)
        y = layout.y - FIELD_H
        # reportlab's choice() crashes on a falsy default value, so use a
        # non-empty placeholder sentinel that extraction treats as "unanswered".
        form_field.choice(
            name=fname, tooltip=tooltip,
            value=DROPDOWN_PLACEHOLDER,
            options=[(DROPDOWN_PLACEHOLDER_LABEL, DROPDOWN_PLACEHOLDER)]
                    + [(o, o) for o in q["options"]],
            x=MARGIN_X, y=y, width=CONTENT_W, height=FIELD_H,
            borderStyle="inset", borderColor=BORDER, borderWidth=1,
            forceBorder=True, fontName=FIELD_FONT, fontSize=FIELD_SIZE,
            fieldFlags="combo",
        )
        layout.y = y - 10
        if q.get("required"):
            required_groups.append({"label": q["label"], "names": [fname]})

    elif qtype == "single_choice":
        names_for_required = [fname]
        for i, opt in enumerate(q["options"]):
            export = option_export_value(i)
            layout.need(OPTION_H)
            y = layout.y - OPTION_H + 4
            form_field.radio(
                name=fname, tooltip=tooltip, value=export, selected=False,
                x=MARGIN_X + 2, y=y, size=13,
                borderColor=BORDER, borderWidth=1, forceBorder=True,
                shape="circle",
            )
            layout.c.setFont(FIELD_FONT, FIELD_SIZE)
            layout.c.setFillColor(INK)
            layout.c.drawString(MARGIN_X + 24, y + 1, opt)
            layout.y = y - 4
        layout.y -= 6
        if q.get("required"):
            required_groups.append({"label": q["label"], "names": names_for_required})

    elif qtype == "multi_choice":
        names = []
        for i, opt in enumerate(q["options"]):
            cb_name = f"{fname}__{option_export_value(i)}"
            names.append(cb_name)
            layout.need(OPTION_H)
            y = layout.y - OPTION_H + 4
            form_field.checkbox(
                name=cb_name, tooltip=tooltip,
                x=MARGIN_X + 2, y=y, size=13,
                borderColor=BORDER, borderWidth=1, forceBorder=True,
                buttonStyle="check",
            )
            layout.c.setFont(FIELD_FONT, FIELD_SIZE)
            layout.c.setFillColor(INK)
            layout.c.drawString(MARGIN_X + 24, y + 1, opt)
            layout.y = y - 4
        layout.y -= 6
        if q.get("required"):
            required_groups.append({"label": q["label"], "names": names})

    layout.space(8)


# ---- pypdf post-processing --------------------------------------------------

def _js_validate_action(spec):
    """Build the JavaScript for a field's validate (/V) event."""
    label = json.dumps(spec["label"])
    if spec["type"] == "number":
        lo, hi = spec.get("min"), spec.get("max")
        checks = []
        if lo is not None:
            checks.append(f"v < {lo}")
        if hi is not None:
            checks.append(f"v > {hi}")
        range_txt = ""
        if lo is not None and hi is not None:
            range_txt = f" between {lo} and {hi}"
        elif lo is not None:
            range_txt = f" >= {lo}"
        elif hi is not None:
            range_txt = f" <= {hi}"
        cond = " || ".join(checks) if checks else "false"
        return (
            "if (event.value != \"\") {"
            "var v = parseFloat(event.value);"
            "if (isNaN(v)) {"
            f"app.alert({label} + \": please enter a number.\");"
            "event.rc = false;"
            "}"
            f"else if ({cond}) {{"
            f"app.alert({label} + \": value must be{range_txt}.\");"
            "event.rc = false;"
            "}"
            "}"
        )
    # text / date pattern
    pattern = spec.get("pattern", "")
    if not pattern:
        return ""
    hint = spec.get("pattern_label") or "the required format"
    js_pattern = json.dumps(pattern)
    js_hint = json.dumps(hint)
    return (
        "if (event.value != \"\") {"
        f"var re = new RegExp({js_pattern});"
        "if (!re.test(event.value)) {"
        f"app.alert({label} + \": does not match \" + {js_hint} + \".\");"
        "event.rc = false;"
        "}"
        "}"
    )


def _js_required_doc(required_groups):
    groups = [{"label": g["label"], "names": g["names"]} for g in required_groups]
    data = json.dumps(groups)
    return (
        f"var reqs = {data};"
        "var missing = [];"
        "for (var i = 0; i < reqs.length; i++) {"
        "var g = reqs[i]; var filled = false;"
        "for (var j = 0; j < g.names.length; j++) {"
        "var f = this.getField(g.names[j]);"
        "if (f != null) { var v = f.value;"
        "if (v != null && v != \"\" && v != \"Off\") { filled = true; break; } }"
        "}"
        "if (!filled) missing.push(g.label);"
        "}"
        "if (missing.length > 0) {"
        "app.alert({cMsg: \"Please complete these required fields:\\n\\n\\u2022 \""
        " + missing.join(\"\\n\\u2022 \"), cTitle: \"Form incomplete\", nIcon: 1});"
        "}"
    )


def _js_action(js):
    return DictionaryObject({
        NameObject("/Type"): NameObject("/Action"),
        NameObject("/S"): NameObject("/JavaScript"),
        NameObject("/JS"): TextStringObject(js),
    })


def _iter_widget_dicts(field_obj):
    """Yield the field's own dict plus any /Kids widget dicts."""
    obj = field_obj.get_object()
    yield obj
    kids = obj.get("/Kids")
    if kids:
        for kid in kids:
            yield kid.get_object()


def _post_process(pdf_bytes, validate_fields, required_groups):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append(reader)

    root = writer._root_object
    acro = root.get("/AcroForm")
    if acro is not None:
        acro = acro.get_object()
        # Make Acrobat regenerate field appearances after fill.
        acro[NameObject("/NeedAppearances")] = BooleanObject(True)

        fields = acro.get("/Fields")
        by_name = {}
        if fields:
            for ref in fields:
                fobj = ref.get_object()
                name = fobj.get("/T")
                if name is not None:
                    by_name[str(name)] = ref

        for spec in validate_fields:
            ref = by_name.get(spec["name"])
            if ref is None:
                continue
            js = _js_validate_action(spec)
            if not js:
                continue
            fobj = ref.get_object()
            aa = DictionaryObject()
            aa[NameObject("/V")] = _js_action(js)
            fobj[NameObject("/AA")] = aa

    # Document-level required check on print & save.
    if required_groups:
        js = _js_required_doc(required_groups)
        doc_aa = DictionaryObject()
        doc_aa[NameObject("/WP")] = _js_action(js)  # WillPrint
        doc_aa[NameObject("/WS")] = _js_action(js)  # WillSave
        root[NameObject("/AA")] = doc_aa

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# ---- extraction -------------------------------------------------------------

def _clean_state(value):
    """Normalize a pypdf field value to a plain string ('' when unset)."""
    if value is None:
        return ""
    s = str(value)
    if s.startswith("/"):
        s = s[1:]
    if s in ("Off",):
        return ""
    return s.strip()


def extract_answers(pdf_bytes, form):
    """Read filled values from ``pdf_bytes`` keyed by question id.

    Returns ``{question_id: value}`` where multi-choice values are lists.
    Unknown / unfilled fields map to '' (or []).
    """
    reader = PdfReader(io.BytesIO(pdf_bytes))
    fields = reader.get_fields() or {}

    def raw(name):
        f = fields.get(name)
        if f is None:
            return ""
        return _clean_state(f.get("/V"))

    answers = {}
    for q in form.schema.get("questions", []):
        qid = q["id"]
        qtype = q["type"]
        fname = field_name(q["id"])

        if qtype in ("short_text", "long_text", "number", "date"):
            answers[qid] = raw(fname)

        elif qtype == "dropdown":
            val = raw(fname)
            if val in (DROPDOWN_PLACEHOLDER, DROPDOWN_PLACEHOLDER_LABEL):
                val = ""
            answers[qid] = val

        elif qtype == "single_choice":
            export = raw(fname)  # e.g. "opt2"
            answers[qid] = _option_from_export(export, q["options"])

        elif qtype == "multi_choice":
            chosen = []
            for i, opt in enumerate(q["options"]):
                cb = f"{fname}__{option_export_value(i)}"
                if raw(cb):
                    chosen.append(opt)
            answers[qid] = chosen
        else:
            answers[qid] = ""

    return answers


def _option_from_export(export, options):
    if not export:
        return ""
    if export.startswith("opt"):
        try:
            i = int(export[3:]) - 1
            if 0 <= i < len(options):
                return options[i]
        except ValueError:
            pass
    # fall back: maybe the export value already equals the option text
    return export if export in options else ""
