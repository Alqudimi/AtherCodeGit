"""تطبيق CI: خطوط أنابيب تُشتق من ملف .gitforge-ci.yml داخل المستودع."""
from django.apps import AppConfig


class CIConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.ci"
    verbose_name = "التكامل المستمر"

    def ready(self) -> None:
        from apps.ci import receivers

        receivers._register()
