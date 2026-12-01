"""نماذج core: سجلات التدقيق، الأنشطة، والنجوم المشتركة."""
from __future__ import annotations

from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    """نموذج أساسي بطوابع زمنية."""

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="أُنشئ في")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="حُدِّث في")

    class Meta:
        abstract = True


class AuditLog(TimeStampedModel):
    """سجل تدقيق: كل عملية حساسة (دخول، تعديل صلاحيات، حذف مستودع...)."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="audit_logs", verbose_name="الفاعل",
    )
    action = models.CharField(max_length=64, db_index=True, verbose_name="الحدث")
    object_type = models.CharField(max_length=64, blank=True, verbose_name="نوع الكائن")
    object_id = models.CharField(max_length=64, blank=True, verbose_name="معرف الكائن")
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name="عنوان IP")
    user_agent = models.CharField(max_length=256, blank=True, verbose_name="وكيل المستخدم")
    metadata = models.JSONField(default=dict, blank=True, verbose_name="تفاصيل")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "سجل تدقيق"
        verbose_name_plural = "سجلات التدقيق"

    def __str__(self) -> str:
        return f"{self.action} @ {self.created_at:%Y-%m-%d %H:%M}"


class ActivityEvent(TimeStampedModel):
    """حدث نشاط عام (دفعة، نجمة، مشكلة...) يظهر في خلاصات المستخدم/المستودع."""

    EVENT_CHOICES = [
        ("push", "دفعة (push)"),
        ("create_repo", "إنشاء مستودع"),
        ("delete_repo", "حذف مستودع"),
        ("fork", "تفريخ"),
        ("star", "نجمة"),
        ("issue_open", "فتح مشكلة"),
        ("issue_close", "إغلاق مشكلة"),
        ("pr_open", "فتح طلب دمج"),
        ("pr_merge", "دمج طلب دمج"),
        ("pr_close", "إغلاق طلب دمج"),
        ("release", "إصدار"),
        ("pipeline", "خط CI"),
        ("member_add", "إضافة عضو"),
        ("member_remove", "إزالة عضو"),
    ]

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="activities",
    )
    event = models.CharField(max_length=32, choices=EVENT_CHOICES, db_index=True)
    repository = models.ForeignKey(
        "repos.Repository", null=True, blank=True,
        on_delete=models.CASCADE, related_name="events",
    )
    org = models.ForeignKey(
        "accounts.Organization", null=True, blank=True,
        on_delete=models.CASCADE, related_name="events",
    )
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["event", "created_at"])]
        verbose_name = "حدث نشاط"
        verbose_name_plural = "أحداث النشاط"

    def __str__(self) -> str:
        return f"{self.event} ({self.id})"


class SearchDoc(TimeStampedModel):
    """فهرس بحث نصي خفيف: وثيقة واحدة لكل كائن قابل للبحث.

    تُحدَّث تلقائياً عبر الإشارات (إنشاء/تعديل مشكلة أو طلب دمج أو مستودع،
    وعند كل دفعة لإعادة فهرسة README). البحث العالمي يستعلم هذا الفهرس
    بمصطلحات مترابطة (AND) بدل جولات icontains متعددة على الجداول الأصلية.
    """

    DOC_TYPES = [
        ("repo", "مستودع"),
        ("readme", "قراءة المستودع"),
        ("issue", "مشكلة"),
        ("pr", "طلب دمج"),
    ]

    key = models.CharField(max_length=180, unique=True, editable=False,
                           verbose_name="مفتاح الوثيقة")
    doc_type = models.CharField(max_length=12, choices=DOC_TYPES, db_index=True)
    title = models.CharField(max_length=300)
    text = models.TextField(blank=True, verbose_name="النص المفهرس")
    repo = models.ForeignKey("repos.Repository", null=True, blank=True,
                             on_delete=models.CASCADE, related_name="search_docs")
    owner = models.CharField(max_length=100, blank=True, verbose_name="المالك")
    url_hint = models.CharField(max_length=320, blank=True, verbose_name="مقصد الرابط")
    is_public = models.BooleanField(default=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["doc_type", "is_public"]),
            models.Index(fields=["repo", "doc_type"]),
        ]
        verbose_name = "وثيقة بحث"
        verbose_name_plural = "فهرس البحث"

    def __str__(self) -> str:
        return f"{self.doc_type}:{self.key}"
