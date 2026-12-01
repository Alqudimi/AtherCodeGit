"""تطبيق طلبات الدمج (Pull/Merge Requests) مع المراجعات."""
from django.apps import AppConfig


class PullsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.pulls"
    verbose_name = "طلبات الدمج"

    def ready(self) -> None:
        from apps.pulls import receivers

        receivers.connect()
