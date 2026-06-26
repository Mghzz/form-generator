"""Server-side validation of submitted answers against a form schema.

This is the authoritative check — regardless of whether the PDF viewer ran the
embedded JavaScript, every rule is re-verified here on upload.

``validate_answers`` takes the normalized schema and a ``{question_id: value}``
mapping (values already extracted from the PDF) and returns a list of error
dicts plus a cleaned answer map.
"""
import re


def _is_blank(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, tuple)):
        return len(value) == 0
    return False


def validate_answers(schema, answers):
    """Return ``(errors, cleaned)``.

    ``errors`` is a list of ``{"question_id", "label", "message"}``.
    ``cleaned`` is a ``{question_id: normalized_value}`` map for display/storage.
    """
    errors = []
    cleaned = {}

    for q in schema.get("questions", []):
        qid = q["id"]
        label = q["label"]
        qtype = q["type"]
        value = answers.get(qid)

        def add_error(message):
            errors.append(
                {"question_id": qid, "label": label, "message": message}
            )

        # Normalize the raw value per type before checking.
        if qtype == "multi_choice":
            if value is None:
                value = []
            elif isinstance(value, str):
                value = [value] if value.strip() else []
            value = [str(v).strip() for v in value if str(v).strip()]
        elif value is not None and not isinstance(value, str):
            value = str(value)
        elif isinstance(value, str):
            value = value.strip()

        cleaned[qid] = value

        # --- required ---
        if q.get("required") and _is_blank(value):
            add_error("This field is required.")
            continue

        # Nothing more to check on an (allowed) empty answer.
        if _is_blank(value):
            continue

        # --- text types ---
        if qtype in ("short_text", "long_text", "date"):
            text = value
            min_len = q.get("min_length")
            max_len = q.get("max_length")
            if min_len and len(text) < min_len:
                add_error(f"Must be at least {min_len} characters.")
            if max_len and len(text) > max_len:
                add_error(f"Must be at most {max_len} characters.")
            pattern = q.get("pattern")
            if pattern and not re.match(pattern, text):
                hint = q.get("pattern_label") or "the required format"
                add_error(f"Does not match {hint}.")

        # --- number ---
        elif qtype == "number":
            try:
                num = float(value)
            except (TypeError, ValueError):
                add_error("Must be a number.")
            else:
                lo = q.get("min")
                hi = q.get("max")
                if lo is not None and num < lo:
                    add_error(f"Must be greater than or equal to {lo}.")
                if hi is not None and num > hi:
                    add_error(f"Must be less than or equal to {hi}.")

        # --- single choice / dropdown ---
        elif qtype in ("single_choice", "dropdown"):
            if value not in q.get("options", []):
                add_error(f"'{value}' is not one of the allowed options.")

        # --- multiple choice ---
        elif qtype == "multi_choice":
            allowed = set(q.get("options", []))
            invalid = [v for v in value if v not in allowed]
            if invalid:
                add_error(
                    "Invalid selection(s): " + ", ".join(invalid) + "."
                )

    return errors, cleaned
