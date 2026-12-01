"""نماذج تجمع التخزين.

نموذج `StorageBackend` يمثل قاعدة بيانات موصولة (PostgreSQL/MySQL/SQL Server/
SQLite/Oracle...) تستقبل كائنات Git. كل قاعدة لها حد اختياري (max_bytes)،
ومجموع حدود القواعد النشطة هو المساحة الكلية المتاحة للمستخدم.
فهرس الكائنات `GitObjectIndex` يبقى في قاعدة التحكم ليعرف النظام أين يوجد
كل كائن، بينما البيانات الثنائية نفسها تُخزَّن في القاعدة الموصولة.
"""
from __future__ import annotations

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.crypto import encrypt_text
from apps.core.models import TimeStampedModel

ENGINE_CHOICES = [
    ("sqlite", "SQLite"),
    ("postgresql", "PostgreSQL"),
    ("mysql", "MySQL / MariaDB"),
    ("mssql", "SQL Server"),
    ("oracle", "Oracle"),
]


class StorageBackend(TimeStampedModel):
    """قاعدة بيانات موصولة بتجمع التخزين."""

    name = models.CharField(max_length=64, unique=True, verbose_name="اسم القاعدة")
    engine = models.CharField(max_length=16, choices=ENGINE_CHOICES, verbose_name="النوع")
    # DSN بصيغة SQLAlchemy مثل postgresql://u:p@host:5432/db — يُخزَّن مشفراً
    dsn_encrypted = models.CharField(max_length=2048, editable=False, verbose_name="DSN مشفر")
    # الحد الاختياري (بالبايت). None = بلا حد (المساحة الكاملة للقاعدة)
    max_bytes = models.BigIntegerField(
        null=True, blank=True, validators=[MinValueValidator(0)],
        verbose_name="الحد الأقصى (بايت)",
    )
    is_active = models.BooleanField(default=True, verbose_name="نشطة")
    # أولوية الاستخدام عند التوزيع (الأقل رقمها أولاً)
    priority = models.PositiveIntegerField(default=100, verbose_name="الأولوية")
    # عدادات محسوبة (بايت مضغوطة)
    used_bytes = models.BigIntegerField(default=0, editable=False, verbose_name="المستخدم")
    objects_count = models.BigIntegerField(default=0, editable=False, verbose_name="عدد الكائنات")
    health = models.CharField(
        max_length=16, default="unknown",
        choices=[("unknown", "غير معروف"), ("ok", "سليمة"), ("down", "معطلة"), ("full", "ممتلئة")],
        editable=False,
    )
    last_error = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["priority", "id"]
        verbose_name = "قاعدة تخزين"
        verbose_name_plural = "قواعد تجمع التخزين"

    def __str__(self) -> str:
        return f"{self.name} ({self.engine})"

    def set_dsn(self, dsn: str) -> None:
        self.dsn_encrypted = encrypt_text(dsn)

    def get_dsn(self) -> str:
        from apps.core.crypto import decrypt_text

        return decrypt_text(self.dsn_encrypted)

    @property
    def effective_limit(self) -> int | None:
        """الحد الفعلي: الصريح، أو الافتراضي العام، أو بلا حد."""
        if self.max_bytes is not None:
            return self.max_bytes
        return settings.GITFORGE.get("DEFAULT_BACKEND_LIMIT_BYTES")

    @property
    def is_full(self) -> bool:
        limit = self.effective_limit
        return limit is not None and self.used_bytes >= limit

    @property
    def free_bytes(self) -> int | None:
        limit = self.effective_limit
        if limit is None:
            return None
        return max(0, limit - self.used_bytes)


class GitObjectIndex(TimeStampedModel):
    """فهرس كائنات Git: يخبر النظام في أي قاعدة موصولة يوجد كل كائن.

    (المحتوى الثنائي نفسه يُخزَّن داخل القاعدة الموصولة عبر SQLAlchemy).
    """

    OBJ_TYPES = [("1", "commit"), ("2", "tree"), ("3", "blob"), ("4", "tag")]

    repo = models.ForeignKey(
        "repos.Repository", on_delete=models.CASCADE, related_name="object_index",
        db_index=True,
    )
    sha = models.CharField(max_length=64, db_index=True)
    obj_type = models.PositiveSmallIntegerField(choices=OBJ_TYPES)
    size = models.BigIntegerField(default=0, verbose_name="الحجم المضغوط")
    raw_size = models.BigIntegerField(default=0, verbose_name="الحجم الخام")
    backend = models.ForeignKey(
        StorageBackend, on_delete=models.PROTECT, related_name="index_entries",
        db_index=True,
    )

    class Meta:
        unique_together = [("repo", "sha")]
        indexes = [models.Index(fields=["repo", "sha"])]
        verbose_name = "فهرس كائن Git"
        verbose_name_plural = "فهارس كائنات Git"

    def __str__(self) -> str:
        return f"{self.sha[:12]}@{self.backend_id}"
