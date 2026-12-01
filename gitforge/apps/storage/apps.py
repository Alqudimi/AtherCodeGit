"""تطبيق تجمع التخزين: عدة قواعد SQL موصولة في نفس الوقت بأحجام وحدود اختيارية."""
from django.apps import AppConfig


class StorageConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.storage"
    verbose_name = "تجمع التخزين"
