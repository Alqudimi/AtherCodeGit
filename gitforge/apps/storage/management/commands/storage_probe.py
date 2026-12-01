"""أمر storage_probe: قياس الحجم الفعلي لكل قاعدة موصولة وصحتها."""
from django.core.management.base import BaseCommand

from apps.storage import pool
from apps.storage.models import StorageBackend


class Command(BaseCommand):
    help = "قياس الحجم الفعلي لقواعد التخزين (pg_database_size أو ما يعادله) وفحص الاتصال"

    def handle(self, *args, **options):
        backends = StorageBackend.objects.all().order_by("priority", "id")
        if not backends:
            self.stdout.write(self.style.WARNING("لا توجد قواعد موصولة."))
            return
        self.stdout.write(self.style.MIGRATE_HEADING("فحص قواعد تجمع التخزين"))
        for backend in backends:
            result = pool.probe_backend(backend)
            if result["ok"]:
                size = result.get("db_size_bytes")
                size_s = "غير مدعوم للمحرك" if size is None else f"{size} بايت"
                self.stdout.write(self.style.SUCCESS(
                    f"✔ {backend.name} ({backend.engine}): الحجم الفعلي={size_s}، "
                    f"المحسوب={backend.used_bytes} بايت، الحد={backend.effective_limit}"))
            else:
                self.stdout.write(self.style.ERROR(
                    f"✘ {backend.name} ({backend.engine}): {result.get('error', '')[:120]}"))
