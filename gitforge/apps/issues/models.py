"""نماذج المشاكل: Issue + Comment + Label + Milestone."""
from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel
from apps.repos.models import Repository

ISSUE_STATES = [("open", "مفتوحة"), ("closed", "مغلقة")]


class Label(TimeStampedModel):
    """تصنيف ملوّن قابل للتطبيق على المشاكل وطلبات الدمج."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="labels")
    name = models.CharField(max_length=64)
    color = models.CharField(max_length=7, default="#0e8a16")  # hex مثل GitHub
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        unique_together = [("repo", "name")]
        verbose_name = "تصنيف"
        verbose_name_plural = "التصنيفات"

    def __str__(self) -> str:
        return f"{self.repo.name}:{self.name}"


class Milestone(TimeStampedModel):
    """محطة زمنية تجمع مشاكل لإصدار مستقبلي."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    due_on = models.DateTimeField(null=True, blank=True, verbose_name="الموعد النهائي")
    state = models.CharField(max_length=8, choices=[("open", "مفتوحة"), ("closed", "مغلقة")],
                             default="open")

    class Meta:
        unique_together = [("repo", "title")]
        verbose_name = "محطة"
        verbose_name_plural = "المحطات"

    def __str__(self) -> str:
        return f"{self.repo.name}:{self.title}"


class Issue(TimeStampedModel):
    """مشكلة داخل مستودع، برقم تسلسلي لكل مستودع."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="issues")
    number = models.PositiveIntegerField(editable=False)
    title = models.CharField(max_length=250)
    body = models.TextField(blank=True)
    state = models.CharField(max_length=8, choices=ISSUE_STATES, default="open", db_index=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                               related_name="authored_issues")
    assignees = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True,
                                       related_name="assigned_issues")
    labels = models.ManyToManyField(Label, blank=True, related_name="issues")
    milestone = models.ForeignKey(Milestone, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="issues")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="closed_issues")
    is_pull_request = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("repo", "number")]
        indexes = [models.Index(fields=["repo", "state"])]
        verbose_name = "مشكلة"
        verbose_name_plural = "المشاكل"

    def save(self, *args, **kwargs):
        if self.number is None:
            last = Issue.objects.filter(repo=self.repo).aggregate(
                m=models.Max("number")
            )["m"] or 0
            self.number = last + 1
        super().save(*args, **kwargs)
        Repository.objects.filter(pk=self.repo_id).update(
            open_issues_count=Issue.objects.filter(repo_id=self.repo_id, state="open").count()
        )

    def __str__(self) -> str:
        return f"#{self.number} {self.title[:50]}"


class Comment(TimeStampedModel):
    """تعليق على مشكلة أو طلب دمج (يكفي معرف المشكلة)."""

    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                               related_name="issue_comments")
    body = models.TextField()
    edited = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["issue", "created_at"])]
        verbose_name = "تعليق"
        verbose_name_plural = "التعليقات"

    def __str__(self) -> str:
        return f"comment#{self.pk} on {self.issue}"
