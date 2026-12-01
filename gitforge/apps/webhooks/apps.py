"""تطبيق الويبهوك: تسليم أحداث GitForge إلى عناوين خارجية بتوقيع HMAC."""
from django.apps import AppConfig


class WebhooksConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.webhooks"
    verbose_name = "الويبهوك"

    def ready(self) -> None:
        from apps.webhooks import receivers

        receivers._register()
