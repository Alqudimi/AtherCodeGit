"""أمر storage_report: تقرير نصي لحالة تجمع التخزين."""
from django.core.management.base import BaseCommand

from apps.storage import pool


def human(n):
    if n is None:
        return "بلا حد"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return str(n)


class Command(BaseCommand):
    help = "عرض حالة تجمع التخزين: القواعد، الحدود، المستخدم، المتبقي"

    def handle(self, *args, **options):
        data = pool.pool_summary()
        self.stdout.write(self.style.MIGRATE_HEADING("حالة تجمع التخزين"))
        self.stdout.write("")
        header = f"{'الاسم':<18} {'النوع':<12} {'نشطة':<6} {'الحد':<12} {'المستخدم':<12} {'المتبقي':<12} {'كائنات':<8} {'الحالة':<8}"
        self.stdout.write(header)
        self.stdout.write("-" * len(header))
        for b in data["backends"]:
            free = "بلا حد" if b["free_bytes"] is None else human(b["free_bytes"])
            self.stdout.write(
                f"{b['name']:<18} {b['engine']:<12} {'نعم' if b['is_active'] else 'لا':<6} "
                f"{human(b['limit_bytes']):<12} {human(b['used_bytes']):<12} {free:<12} "
                f"{b['objects_count']:<8} {b['health']:<8}"
            )
        self.stdout.write("")
        total_limit = data["total_limit_bytes"]
        self.stdout.write(f"المساحة الكلية المتاحة: {human(total_limit)}")
        self.stdout.write(f"المستخدم الكلي: {human(data['total_used_bytes'])}")
        if data["total_free_bytes"] is not None:
            self.stdout.write(f"المتبقي الكلي: {human(data['total_free_bytes'])}")
        if data["unlimited_backends"]:
            self.stdout.write(self.style.WARNING(
                f"ملاحظة: {data['unlimited_backends']} قاعدة بلا حد (مساحتها غير محدودة في المجموع)"))
        full = [b["name"] for b in data["backends"] if b["is_full"]]
        if full:
            self.stdout.write(self.style.ERROR(f"قواعد ممتلئة: {', '.join(full)}"))
