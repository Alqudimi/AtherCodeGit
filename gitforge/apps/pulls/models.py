"""نماذج طلبات الدمج: PullRequest + Review.

الحالة تتحدث تلقائياً عند الدفع: مرجع المصدر يتحرك → حالة المجموعة
(microsoft/mergeable) تُحسب عند العرض؛ الإغلاق/الدمج يُسجَّل تاريخياً.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel
from apps.issues.models import Issue
from apps.repos.models import Repository

PR_STATES = [("open", "مفتوح"), ("merged", "مدموج"), ("closed", "مغلق")]
REVIEW_STATES = [
    ("approved", "مُوافَق"),
    ("changes_requested", "طلب تغييرات"),
    ("commented", "تعليق"),
    ("pending", "معلّق"),
]
MERGE_METHODS = [
    ("merge", "دمج عادي (merge commit)"),
    ("fast_forward", "دمج سريع فقط"),
]


class PullRequest(TimeStampedModel):
    """طلب دمج: فرع مصدر → فرع هدف داخل نفس المستودع (أو عبر forks لاحقاً)."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="pull_requests")
    number = models.PositiveIntegerField(editable=False)
    title = models.CharField(max_length=250)
    body = models.TextField(blank=True)
    state = models.CharField(max_length=8, choices=PR_STATES, default="open", db_index=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                               related_name="authored_prs")
    source_branch = models.CharField(max_length=256, verbose_name="فرع المصدر")
    target_branch = models.CharField(max_length=256, verbose_name="الفرع الهدف")
    assignees = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True,
                                       related_name="assigned_prs")
    labels = models.ManyToManyField("issues.Label", blank=True, related_name="pull_requests")
    milestone = models.ForeignKey("issues.Milestone", null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="pull_requests")
    merged_at = models.DateTimeField(null=True, blank=True)
    merged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="merged_prs")
    merge_commit_sha = models.CharField(max_length=64, blank=True)
    merge_method_used = models.CharField(max_length=16, blank=True)
    head_sha = models.CharField(max_length=64, blank=True, editable=False)
    closed_at = models.DateTimeField(null=True, blank=True)

    # ربط اختياري بمشكلة عامة (issue) كتعقب
    tracking_issue = models.ForeignKey(Issue, null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="pull_requests")

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("repo", "number")]
        indexes = [models.Index(fields=["repo", "state"])]
        verbose_name = "طلب دمج"
        verbose_name_plural = "طلبات الدمج"

    def save(self, *args, **kwargs):
        if self.number is None:
            last = PullRequest.objects.filter(repo=self.repo).aggregate(
                m=models.Max("number")
            )["m"] or 0
            self.number = last + 1
        super().save(*args, **kwargs)

    def approvals_count(self) -> int:
        return self.reviews.filter(state="approved").count()

    def __str__(self) -> str:
        return f"PR#{self.number} {self.title[:40]}"


class Review(TimeStampedModel):
    """مراجعة طلب دمج: موافقة / طلب تغييرات / تعليق (بآخر حالة لكل مراجع)."""

    pull_request = models.ForeignKey(PullRequest, on_delete=models.CASCADE,
                                     related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="pr_reviews")
    state = models.CharField(max_length=20, choices=REVIEW_STATES, default="commented")
    body = models.TextField(blank=True)
    submitted_sha = models.CharField(max_length=64, blank=True, verbose_name="الالتزام المراجَع")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "مراجعة"
        verbose_name_plural = "المراجعات"

    def __str__(self) -> str:
        return f"{self.reviewer} → PR#{self.pull_request.number} ({self.state})"


class ReviewComment(TimeStampedModel):
    """تعليق على مستوى سطر الكود داخل مراجعة طلب دمج.

    يرتبط بمسار ملف وسطر (في الطرف الجديد new أو القديم old) من فرق الطلب،
    ويدعم الخيوط عبر in_reply_to (الردود تتبع التعليق الجذر) وحالة الحل resolved.
    """

    SIDE_CHOICES = [("new", "الطرف الجديد"), ("old", "الطرف القديم")]

    pull_request = models.ForeignKey(PullRequest, on_delete=models.CASCADE,
                                     related_name="review_comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                               on_delete=models.SET_NULL, related_name="review_comments")
    file_path = models.CharField(max_length=400, verbose_name="مسار الملف")
    line = models.PositiveIntegerField(verbose_name="رقم السطر")
    side = models.CharField(max_length=4, choices=SIDE_CHOICES, default="new",
                            verbose_name="الطرف")
    commit_sha = models.CharField(max_length=64, blank=True, editable=False,
                                  verbose_name="الالتزام عند التعليق")
    body = models.TextField(verbose_name="نص التعليق")
    in_reply_to = models.ForeignKey("self", null=True, blank=True,
                                    on_delete=models.CASCADE,
                                    related_name="replies", verbose_name="رد على")
    resolved = models.BooleanField(default=False, verbose_name="محلول")

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["pull_request", "file_path", "side", "line"]),
            models.Index(fields=["pull_request", "resolved"]),
        ]
        verbose_name = "تعليق مراجعة سطري"
        verbose_name_plural = "تعليقات المراجعة السطرية"

    def __str__(self) -> str:
        return f"line-comment#{self.pk} {self.file_path}:{self.line} on PR#{self.pull_request.number}"
