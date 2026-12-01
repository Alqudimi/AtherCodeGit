"""تطبيق المشاكل (Issues): تتبع العمل والتصنيفات والمحطات."""
from django.apps import AppConfig


class IssuesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.issues"
    verbose_name = "المشاكل"
