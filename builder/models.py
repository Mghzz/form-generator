from django.db import models


class FormTemplate(models.Model):
    """A form definition built by a (non-technical) user.

    The actual question list lives in ``schema`` as JSON so the builder UI can
    evolve without migrations. See ``builder.schema`` for the canonical shape
    and ``normalize_schema`` for validation/coercion of incoming data.
    """

    title = models.CharField(max_length=200, default="Untitled form")
    description = models.TextField(blank=True, default="")
    schema = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.title} (#{self.pk})"

    @property
    def questions(self):
        return self.schema.get("questions", [])

    @property
    def question_count(self):
        return len(self.questions)


class Submission(models.Model):
    """A filled PDF uploaded back, with extracted data and validation result."""

    form = models.ForeignKey(
        FormTemplate, on_delete=models.CASCADE, related_name="submissions"
    )
    uploaded_file = models.FileField(upload_to="submissions/", blank=True, null=True)
    data = models.JSONField(default=dict)
    errors = models.JSONField(default=list)
    is_valid = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        state = "valid" if self.is_valid else "invalid"
        return f"Submission #{self.pk} for {self.form.title} ({state})"
