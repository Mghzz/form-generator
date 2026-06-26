from django.urls import path

from . import views

app_name = "builder"

urlpatterns = [
    # HTML pages
    path("", views.index, name="index"),
    path("forms/new/", views.build, name="build_new"),
    path("forms/<int:pk>/edit/", views.build, name="build_edit"),
    path("forms/<int:pk>/", views.form_detail, name="form_detail"),
    path("forms/<int:pk>/pdf/", views.download_pdf, name="download_pdf"),
    path("forms/<int:pk>/upload/", views.upload, name="upload"),
    path("forms/<int:pk>/delete/", views.delete_form, name="delete_form"),
    path("submissions/<int:pk>/", views.submission_detail, name="submission_detail"),

    # JSON API (CSRF-exempt, for service-to-service integration)
    path("api/forms/", views.api_forms, name="api_forms"),
    path("api/forms/<int:pk>/", views.api_form_detail, name="api_form_detail"),
    path("api/forms/<int:pk>/pdf/", views.api_form_pdf, name="api_form_pdf"),
    path("api/forms/<int:pk>/submit/", views.api_form_submit, name="api_form_submit"),
    path("api/submissions/<int:pk>/", views.api_submission, name="api_submission"),
]
