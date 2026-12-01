"""نماذج المستودعات: Repository + Star + Watch + Collaborator.

المستودع مرتبط بمالك (مستخدم أو منظمة) وقاعدة تخزين "رئيسية" اختيارية من
تجمع التخزين؛ كائناته موزعة على القواعد الموصولة عبر الفهرس في apps.storage.
"""
from __future__ import annotations

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.text import slugify

from apps.core.models import TimeStampedModel

NAME_VALIDATOR = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$",
    "اسم المستودع: حروف/أرقام/نقاط/شرطات (يبدأ بحرف أو رقم)",
)

VISIBILITY = [
    ("public", "عام — أي شخص يستطيع الاستنساخ"),
    ("internal", "داخلي — أي مستخدم مسجل"),
    ("private", "خاص — المالك والمتعاونون فقط"),
]
VISIBILITY_VALUES = [v for v, _ in VISIBILITY]

COLLAB_ROLES = [
    ("admin", "مدير (كل الصلاحيات)"),
    ("maintain", "صائن"),
    ("push", "دفع"),
    ("pull", "سحب فقط"),
]
COLLAB_ROLE_VALUES = [r for r, _ in COLLAB_ROLES]


def _rank(lst, v):
    return lst.index(v) if v in lst else -1


class Repository(TimeStampedModel):
    """مستودع Git — قلب GitForge."""

    name = models.CharField(max_length=100, validators=[NAME_VALIDATOR], verbose_name="الاسم")
    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.CASCADE, related_name="owned_repositories", verbose_name="مالك مستخدم",
    )
    owner_org = models.ForeignKey(
        "accounts.Organization", null=True, blank=True,
        on_delete=models.CASCADE, related_name="repositories", verbose_name="مالك منظمة",
    )
    description = models.TextField(blank=True, verbose_name="الوصف")
    visibility = models.CharField(max_length=10, choices=VISIBILITY, default="public")
    default_branch = models.CharField(max_length=200, default="main", verbose_name="الفرع الافتراضي")
    topics = models.JSONField(default=list, blank=True, verbose_name="الموضوعات")
    homepage = models.URLField(blank=True, verbose_name="الصفحة الرئيسية")

    # قاعدة التخزين الرئيسية (اختيارية) — عند الامتلاء يتوزع الباقي على التجمع
    storage_backend = models.ForeignKey(
        "storage.StorageBackend", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="repositories", verbose_name="قاعدة التخزين",
    )

    # التفريخ (Fork)
    fork_parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="forks", verbose_name="أصل التفريخ",
    )
    is_mirror = models.BooleanField(default=False, verbose_name="مرآة")
    is_active = models.BooleanField(default=True, verbose_name="نشط")

    # عدادات مخبأة
    stars_count = models.PositiveIntegerField(default=0, editable=False)
    forks_count = models.PositiveIntegerField(default=0, editable=False)
    open_issues_count = models.PositiveIntegerField(default=0, editable=False)
    size_bytes = models.BigIntegerField(default=0, editable=False, verbose_name="الحجم")

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "مستودع"
        verbose_name_plural = "المستودعات"

    # ------------------------------------------------------------- helpers
    @property
    def owner_name(self) -> str:
        return (self.owner_org.name if self.owner_org else self.owner_user.username) \
            if (self.owner_org or self.owner_user) else ""

    @property
    def slug(self) -> str:
        return f"{self.owner_name}/{self.name}"

    @property
    def owner(self):
        return self.owner_org or self.owner_user

    def clean(self):
        if not self.owner_user and not self.owner_org:
            raise ValidationError("يجب تحديد مالك: مستخدم أو منظمة.")
        if self.owner_user and self.owner_org:
            raise ValidationError("مالك واحد فقط: مستخدم أو منظمة.")
        name = slugify(self.name, allow_unicode=False).replace("-", "_")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$", self.name):
            raise ValidationError({"name": "اسم مستودع غير صالح."})
        # تفرد (المالك، الاسم) بين المستودعات النشطة
        dupes = Repository.objects.filter(
            Q(owner_user=self.owner_user, owner_org=self.owner_org) & Q(name=self.name),
            is_active=True,
        )
        if self.pk:
            dupes = dupes.exclude(pk=self.pk)
        if dupes.exists():
            raise ValidationError({"name": "يوجد مستودع بنفس الاسم عند هذا المالك."})

    def save(self, *args, **kwargs):
        skip = kwargs.pop("skip_clean", False)
        if not skip:
            self.full_clean()
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return f"/app/repo.html?repo={self.slug}"

    # --------------------------------------------------------- permissions
    def _org_role(self, user) -> str | None:
        if self.owner_org is None or user is None or not user.is_authenticated:
            return None
        return self.owner_org.role_of(user)

    def _collab_role(self, user) -> str | None:
        if user is None or not user.is_authenticated:
            return None
        c = self.collaborators.filter(user=user).first()
        return c.role if c else None

    def is_owner(self, user) -> bool:
        if user is None or not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        return (self.owner_user == user) or (
            self.owner_org is not None and
            self.owner_org.require_role(user, "owner")
        )

    def can_read(self, user) -> bool:
        """قراءة/استنساخ: عام للجميع، داخلي للمسجلين، خاص للمخوّلين."""
        if self.visibility == "public":
            return True
        if user is None or not user.is_authenticated:
            return False
        if user.is_staff or self.is_owner(user):
            return True
        if self.visibility == "internal":
            return True
        # خاص: عضو منظمة أو متعاون
        if self._org_role(user) is not None:
            return True
        return self._collab_role(user) is not None

    def can_write(self, user) -> bool:
        """دفع/إنشاء فروع/إدارة مشاكل."""
        if user is None or not user.is_authenticated:
            return False
        if user.is_staff or self.is_owner(user):
            return True
        org_role = self._org_role(user)
        org_ranks = ["owner", "admin", "maintainer", "developer", "reporter", "guest"]
        if org_role and _rank(org_ranks, org_role) >= _rank(org_ranks, "developer"):
            return True
        collab = self._collab_role(user)
        if collab and _rank(COLLAB_ROLE_VALUES, collab) >= _rank(COLLAB_ROLE_VALUES, "push"):
            return True
        return False

    def can_admin(self, user) -> bool:
        """إعدادات/حذف المستودع."""
        if user is None or not user.is_authenticated:
            return False
        if user.is_staff or self.is_owner(user):
            return True
        org_role = self._org_role(user)
        if org_role in ("owner", "admin", "maintainer"):
            return True
        return self._collab_role(user) == "admin"

    # ------------------------------------------------------------ URLs
    def clone_url_http(self) -> str:
        from django.conf import settings as s

        return f"{s.GITFORGE_EXTERNAL_URL}/git/{self.slug}.git"

    def __str__(self) -> str:
        return self.slug


class Collaborator(TimeStampedModel):
    """متعاون خارجي على مستودع واحد بدور محدد."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="collaborators")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="repo_collaborations")
    role = models.CharField(max_length=10, choices=COLLAB_ROLES, default="push")

    class Meta:
        unique_together = [("repo", "user")]
        verbose_name = "متعاون"
        verbose_name_plural = "المتعاونون"

    def __str__(self) -> str:
        return f"{self.user}@{self.repo.name}:{self.role}"


class Star(TimeStampedModel):
    """نجمة مستخدم على مستودع."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="stars")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="starred")

    class Meta:
        unique_together = [("repo", "user")]
        verbose_name = "نجمة"
        verbose_name_plural = "النجوم"


class Watch(TimeStampedModel):
    """متابعة إشعارات مستودع."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="watchers")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="watching")
    events = models.JSONField(default=list, blank=True)

    class Meta:
        unique_together = [("repo", "user")]
        verbose_name = "متابعة"
        verbose_name_plural = "المتابعات"


class Release(TimeStampedModel):
    """إصدار: وسم Git + ملاحظات إصدار (مشابه لـ GitHub Releases)."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="releases")
    tag_name = models.CharField(max_length=200, verbose_name="الوسم")
    name = models.CharField(max_length=200, blank=True, verbose_name="عنوان الإصدار")
    body = models.TextField(blank=True, verbose_name="ملاحظات الإصدار")
    draft = models.BooleanField(default=False, verbose_name="مسودة")
    prerelease = models.BooleanField(default=False, verbose_name="إصدار مسبق")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="releases")
    commit_sha = models.CharField(max_length=64, blank=True)

    class Meta:
        unique_together = [("repo", "tag_name")]
        ordering = ["-created_at"]
        verbose_name = "إصدار"
        verbose_name_plural = "الإصدارات"

    def __str__(self) -> str:
        return f"{self.repo.name} {self.tag_name}"
