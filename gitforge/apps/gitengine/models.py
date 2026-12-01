"""نماذج محرك Git: المراجع (فروع/وسوم) وسياسات حماية الفروع."""
from __future__ import annotations

from django.db import models

from apps.core.models import TimeStampedModel


class GitRef(TimeStampedModel):
    """مرجع Git داخل مستودع (فرع refs/heads/* أو وسم refs/tags/*)."""

    repo = models.ForeignKey(
        "repos.Repository", on_delete=models.CASCADE, related_name="refs"
    )
    name = models.CharField(max_length=256, verbose_name="الاسم الكامل مثل refs/heads/main")
    sha = models.CharField(max_length=64, db_index=True)
    peeled = models.CharField(max_length=64, blank=True, verbose_name="الشيف المقشور")

    class Meta:
        unique_together = [("repo", "name")]
        verbose_name = "مرجع Git"
        verbose_name_plural = "مراجع Git"

    def __str__(self) -> str:
        return f"{self.repo.slug}@{self.name}"

    @property
    def is_branch(self) -> bool:
        return self.name.startswith("refs/heads/")

    @property
    def short_name(self) -> str:
        return self.name.removeprefix("refs/heads/").removeprefix("refs/tags/")


class BranchProtection(TimeStampedModel):
    """حماية فرع: منع الإجبار، مراجعات مطلوبة، أصحاب الصلاحية."""

    repo = models.ForeignKey(
        "repos.Repository", on_delete=models.CASCADE, related_name="branch_protections"
    )
    pattern = models.CharField(max_length=200, verbose_name="نمط الاسم (مثل main أو release/*)")
    allow_force_push = models.BooleanField(default=False, verbose_name="السماح بالدفع الإجباري")
    allow_deletion = models.BooleanField(default=False, verbose_name="السماح بالحذف")
    required_approvals = models.PositiveSmallIntegerField(default=0, verbose_name="مراجعات مطلوبة")
    dismiss_stale_reviews = models.BooleanField(default=True, verbose_name="إسقاط المراجعات القديمة")

    class Meta:
        unique_together = [("repo", "pattern")]
        verbose_name = "حماية فرع"
        verbose_name_plural = "حماية الفروع"

    def matches(self, ref_name: str) -> bool:
        short = ref_name.removeprefix("refs/heads/")
        if self.pattern == short or self.pattern == ref_name:
            return True
        if self.pattern.endswith("*"):
            return short.startswith(self.pattern[:-1])
        return False

    def __str__(self) -> str:
        return f"{self.repo.slug}:{self.pattern}"
