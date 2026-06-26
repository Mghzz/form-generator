"""Canonical form schema: question types, normalization, and field naming.

A form ``schema`` is a dict::

    {"questions": [ <question>, ... ]}

Each ``question`` is a dict with these keys (extra keys are dropped)::

    {
        "id":            "q1",            # stable, unique within the form
        "type":          "short_text",    # one of QUESTION_TYPES
        "label":         "Full name",
        "help":          "",              # optional helper text shown on the PDF
        "required":      true,
        "pattern":       "",              # regex source, text types only
        "pattern_label": "",              # human description used in error text
        "min_length":    null,            # int or null, text types
        "max_length":    null,            # int or null, text types
        "min":           null,            # number, `number` type
        "max":           null,            # number, `number` type
        "options":       ["A", "B"]       # choice types
    }

This module is import-safe with no Django dependency so it can be reused by
other services or unit-tested in isolation.
"""
import re

# type -> human label
QUESTION_TYPES = {
    "short_text": "Short text",
    "long_text": "Paragraph",
    "number": "Number",
    "date": "Date (YYYY-MM-DD)",
    "single_choice": "Single choice",
    "multi_choice": "Multiple choice",
    "dropdown": "Dropdown",
}

TEXT_TYPES = {"short_text", "long_text"}
CHOICE_TYPES = {"single_choice", "multi_choice", "dropdown"}

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"

# A few friendly presets the builder UI can offer for text patterns.
PATTERN_PRESETS = {
    "email": {
        "label": "Email address",
        "pattern": r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    },
    "phone": {
        "label": "Phone number",
        "pattern": r"^\+?[0-9\s\-()]{7,}$",
    },
    "digits": {
        "label": "Digits only",
        "pattern": r"^\d+$",
    },
    "letters": {
        "label": "Letters only",
        "pattern": r"^[A-Za-z\s]+$",
    },
}


class SchemaError(ValueError):
    """Raised when an incoming schema cannot be coerced into a valid form."""


def _to_int_or_none(value):
    if value in (None, "", False):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_number_or_none(value):
    if value in (None, "", False):
        return None
    try:
        f = float(value)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return None


def field_name(question_id):
    """PDF AcroForm field name for a question (kept stable & ASCII-safe)."""
    safe = re.sub(r"[^A-Za-z0-9_]", "_", str(question_id))
    return f"q_{safe}"


def option_export_value(index):
    """Export value used for a single checkbox / radio option (1-based)."""
    return f"opt{index + 1}"


def normalize_question(raw, index):
    """Validate & coerce one incoming question dict. Raises SchemaError."""
    if not isinstance(raw, dict):
        raise SchemaError(f"Question #{index + 1} is not an object.")

    qtype = raw.get("type")
    if qtype not in QUESTION_TYPES:
        raise SchemaError(
            f"Question #{index + 1} has unknown type {qtype!r}."
        )

    label = str(raw.get("label", "")).strip()
    if not label:
        raise SchemaError(f"Question #{index + 1} is missing a label.")

    qid = str(raw.get("id") or f"q{index + 1}").strip()

    q = {
        "id": qid,
        "type": qtype,
        "label": label,
        "help": str(raw.get("help", "")).strip(),
        "required": bool(raw.get("required", False)),
        "pattern": "",
        "pattern_label": "",
        "min_length": None,
        "max_length": None,
        "min": None,
        "max": None,
        "options": [],
    }

    if qtype in TEXT_TYPES:
        pattern = str(raw.get("pattern", "")).strip()
        if pattern:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise SchemaError(
                    f"Question '{label}' has an invalid pattern: {exc}"
                )
            q["pattern"] = pattern
            q["pattern_label"] = str(raw.get("pattern_label", "")).strip()
        q["min_length"] = _to_int_or_none(raw.get("min_length"))
        q["max_length"] = _to_int_or_none(raw.get("max_length"))

    elif qtype == "number":
        q["min"] = _to_number_or_none(raw.get("min"))
        q["max"] = _to_number_or_none(raw.get("max"))

    elif qtype == "date":
        q["pattern"] = DATE_PATTERN
        q["pattern_label"] = "date in YYYY-MM-DD format"

    if qtype in CHOICE_TYPES:
        options = raw.get("options") or []
        cleaned = [str(o).strip() for o in options if str(o).strip()]
        if not cleaned:
            raise SchemaError(
                f"Question '{label}' needs at least one option."
            )
        # de-duplicate while preserving order
        seen = set()
        unique = []
        for o in cleaned:
            if o not in seen:
                seen.add(o)
                unique.append(o)
        q["options"] = unique

    return q


def normalize_schema(raw):
    """Validate & coerce a full incoming schema. Raises SchemaError.

    Ensures unique question ids and at least one question.
    """
    if not isinstance(raw, dict):
        raise SchemaError("Schema must be an object.")
    questions = raw.get("questions")
    if not isinstance(questions, list) or not questions:
        raise SchemaError("A form needs at least one question.")

    normalized = []
    used_ids = set()
    for i, rawq in enumerate(questions):
        q = normalize_question(rawq, i)
        # guarantee uniqueness of ids
        base = q["id"]
        candidate = base
        n = 1
        while candidate in used_ids:
            n += 1
            candidate = f"{base}_{n}"
        q["id"] = candidate
        used_ids.add(candidate)
        normalized.append(q)

    return {"questions": normalized}
