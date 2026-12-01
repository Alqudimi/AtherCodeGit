"""نموذج الإشعارات الداخلية للمستخدمين.

إشعار واحد لكل مستلم: فاعل + فعل + موضوع (مشكلة/طلب دمج/مستودع...)
مع مقتطف نصي، وربط جاهز للواجهة الأمامية (أسماء الصفحات متفق عليها
مع AtherCodeGit).
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel

VERBS = [
    ("mentioned", "أشار إليك"),
    ("assigned", "عيّنك مسؤولاً"),
    ("issue_opened", "فتح مشكلة"),
    ("issue_closed", "أغلق مشكلة"),
    ("comment_added", "علّق"),
    ("pr_opened", "فتح طلب دمج"),
    ("pr_merged", "دمج طلب دمج"),
    ("pr_closed", "أغلق طلب دمج"),
    ("review_approved", "وافق على طلب دمج"),
    ("review_changes", "طلب تعديلات"),
    ("review_comment", "راجع طلب دمج"),
    ("repo_starred", "أعطى نجمة"),
    ("repo_forked", "فرّخ مستودعك"),
    ("collaborator_added", "أضافك متعاوناً"),
    ("member_added", "أضافك إلى منظمة"),
]
VERB_VALUES = [v for v, _ in VERBS]

SUBJECTS = [
    ("issue", "مشكلة"),
    ("pull_request", "طلب دمج"),
    ("repo", "مستودع"),
    ("org", "منظمة"),
]


class Notification(TimeStampedModel):
    """إشعار لمستلم واحد (لكل مستلم صف مستقل)."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="notifications", verbose_name="المستلم",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="notifications_sent",
        verbose_name="الفاعل",
    )
    verb = models.CharField(max_length=32, choices=VERBS, db_index=True)
    repo = models.ForeignKey(
        "repos.Repository", null=True, blank=True,
        on_delete=models.CASCADE, related_name="notifications",
    )
    subject_type = models.CharField(max_length=16, choices=SUBJECTS, default="repo")
    subject_number = models.PositiveIntegerField(null=True, blank=True)
    title = models.CharField(max_length=300, blank=True, verbose_name="عنوان الموضوع")
    snippet = models.TextField(blank=True, verbose_name="مقتطف")
    url = models.CharField(max_length=300, blank=True, verbose_name="رابط الواجهة")
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "is_read"]),
            models.Index(fields=["recipient", "-created_at"]),
        ]
        verbose_name = "إشعار"
        verbose_name_plural = "الإشعارات"

    def __str__(self) -> str:
        return f"{self.verb} → {self.recipient_id} ({self.subject_type})"

    def mark_read(self) -> None:
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=["is_read", "read_at", "updated_at"])
