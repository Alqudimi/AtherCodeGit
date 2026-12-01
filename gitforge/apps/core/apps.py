"""تطبيق core: أدوات مشتركة (تشفير، صلاحيات، سجلات تدقيق، تحديد معدل)."""
from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "GitForge الأساس"

    def ready(self) -> None:
        from apps.core import activity_receivers, receivers_search

        activity_receivers._register()
        receivers_search._register()
