from django.contrib import admin

from .models import FormTemplate, Submission


@admin.register(FormTemplate)
class FormTemplateAdmin(admin.ModelAdmin):
    list_display = ("title", "question_count", "updated_at")
    search_fields = ("title", "description")


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ("id", "form", "is_valid", "created_at")
    list_filter = ("is_valid", "form")
