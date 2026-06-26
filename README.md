# Form Generator

A small, fast Django web app where a **non-technical user builds forms**, downloads
them as **fillable PDFs**, fills them **offline**, then **uploads the filled PDF** to
have all the data **extracted and validated** automatically.

Designed to be dropped into an existing **Django + Node.js** stack: the `builder`
app is self-contained and also exposes a clean **JSON API** for service-to-service use.

---

## Features

- **No-code form builder** — add questions of type:
  short text, paragraph, number, date, single choice, multiple choice, dropdown.
- **Per-question rules** — required, regex pattern (with email/phone/digits/letters
  presets or custom), min/max length, numeric min/max, choice options.
- **Fillable PDF output** with real AcroForm fields (text boxes, checkboxes, radios,
  dropdowns).
- **Two layers of validation:**
  1. **In-PDF JavaScript** — pattern / numeric-range checks fire on the field, and a
     required-fields check runs on print/save. *(Runs in Adobe Acrobat / Reader; browser
     PDF viewers ignore embedded JS — that's expected.)*
  2. **Server-side validation on upload** — the authoritative guarantee. Every rule is
     re-checked when the filled PDF comes back, regardless of which viewer was used.
- **Data extraction** — uploaded PDFs are parsed and answers shown in a table + raw JSON.
- **JSON API** for integration.

---

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (use: source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

**Flow:** *New Form* → add questions → *Save* → *Download PDF* → fill it (Adobe Reader
recommended for offline error prompts) → on the form page, *Upload* the filled PDF →
see extracted data + any validation errors.

---

## Integrating into an existing Django project

The `builder` app has no hard dependencies on this project's settings.

1. Copy the `builder/` package into your project.
2. `pip install reportlab pypdf`
3. Add `"builder"` to `INSTALLED_APPS`.
4. Include its URLs, e.g. in your root `urls.py`:
   ```python
   path("forms/", include("builder.urls")),
   ```
5. `python manage.py migrate builder`

Ensure `MEDIA_ROOT` / `MEDIA_URL` are configured (uploaded PDFs are stored there).

---

## JSON API (for Node.js / Django service-to-service)

All API endpoints are CSRF-exempt for server-to-server calls. Base path matches where
you mounted `builder.urls` (below assumes mounted at `/`).

| Method | Path | Purpose |
|--------|------|---------|
| `GET`  | `/api/forms/` | List forms |
| `POST` | `/api/forms/` | Create a form (JSON body, see schema below) |
| `GET`  | `/api/forms/<id>/` | Get one form |
| `PUT`  | `/api/forms/<id>/` | Update a form |
| `DELETE` | `/api/forms/<id>/` | Delete a form |
| `GET`  | `/api/forms/<id>/pdf/` | Download the fillable PDF (`application/pdf`) |
| `POST` | `/api/forms/<id>/submit/` | Upload a filled PDF (multipart field `file`) → extracted + validated JSON |
| `GET`  | `/api/submissions/<id>/` | Get a stored submission |

### Create-form request body

```json
{
  "title": "Job application",
  "description": "Please complete all required fields.",
  "schema": {
    "questions": [
      { "id": "name",  "type": "short_text", "label": "Full name", "required": true, "min_length": 2 },
      { "id": "email", "type": "short_text", "label": "Email", "required": true,
        "pattern": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", "pattern_label": "an email address" },
      { "id": "age",   "type": "number", "label": "Age", "min": 18, "max": 99, "required": true },
      { "id": "role",  "type": "dropdown", "label": "Role", "required": true,
        "options": ["Engineer", "Designer", "PM"] },
      { "id": "langs", "type": "multi_choice", "label": "Languages",
        "options": ["Python", "JavaScript", "Go"] }
    ]
  }
}
```

### Submit-response body

```json
{
  "id": 12,
  "form_id": 3,
  "is_valid": false,
  "errors": [
    { "question_id": "age", "label": "Age", "message": "Must be greater than or equal to 18." }
  ],
  "data": { "name": "Alice", "email": "alice@example.com", "age": "16", "role": "PM", "langs": ["Python"] },
  "created_at": "2026-06-26T12:00:00+00:00"
}
```

### Example: Node.js calling the service

```js
// create a form
const res = await fetch("http://localhost:8000/api/forms/", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(formSchema),
});
const { id } = await res.json();

// fetch the fillable PDF
const pdf = await fetch(`http://localhost:8000/api/forms/${id}/pdf/`);
const pdfBuffer = Buffer.from(await pdf.arrayBuffer());

// later: upload a filled PDF and read back the extracted/validated data
const fd = new FormData();
fd.append("file", new Blob([filledBuffer], { type: "application/pdf" }), "filled.pdf");
const out = await fetch(`http://localhost:8000/api/forms/${id}/submit/`, { method: "POST", body: fd });
const result = await out.json(); // { is_valid, errors, data }
```

---

## Question types & rule reference

| Type | PDF widget | Supported rules |
|------|-----------|-----------------|
| `short_text` | text field | `required`, `pattern`, `min_length`, `max_length` |
| `long_text` | multiline text field | `required`, `pattern`, `min_length`, `max_length` |
| `number` | text field (numeric) | `required`, `min`, `max` |
| `date` | text field | `required` (validated `YYYY-MM-DD`) |
| `single_choice` | radio group | `required`, `options` |
| `multi_choice` | checkboxes | `required` (≥1 checked), `options` |
| `dropdown` | combo box | `required`, `options` |

---

## Project layout

```
formgen/            Django project (settings, urls, wsgi/asgi)
builder/            The reusable app
  schema.py         Canonical schema + normalization/validation of definitions
  validation.py     Authoritative server-side answer validation
  pdf_utils.py      Fillable-PDF generation (reportlab + pypdf) and extraction
  views.py          HTML pages + JSON API
  models.py         FormTemplate, Submission
  templates/, static/
```

## Notes & limitations

- Embedded PDF JavaScript validation **only runs in Adobe Acrobat/Reader**. Browser and
  macOS Preview viewers ignore it — which is why server-side validation on upload is the
  real enforcement point.
- This is a test app: `DEBUG=True`, a baked-in `SECRET_KEY`, no auth, SQLite. Harden these
  before any production use.
