"""محرك Git: مخزن كائنات SQL + بروتوكول Git الذكي عبر Dulwich."""
from django.apps import AppConfig


class GitEngineConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.gitengine"
    verbose_name = "محرك Git"

    def ready(self) -> None:
        # إبطال الكاش آلياً عند الدفع/الحذف
        from apps.gitengine import cache

        cache.connect()
