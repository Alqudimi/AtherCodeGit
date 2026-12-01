"""نماذج الحسابات: المستخدم، المنظمة، العضويات، مفاتيح SSH، توكنات الوصول."""
from __future__ import annotations

import base64
import hashlib

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

from apps.core.crypto import encrypt_text, new_token, sha256_hex
from apps.core.models import TimeStampedModel

USERNAME_VALIDATOR = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,38}$",
    "الاسم يبدأ بحرف/رقم ويحتوي حروفاً وأرقاماً و _ . - فقط (حتى 39 محرفاً)",
)

ORG_ROLES = [
    ("owner", "مالك"),          # كل الصلاحيات بما فيها الحذف
    ("admin", "مشرف"),          # إدارة الأعضاء والمستودعات
    ("maintainer", "صائن"),     # إدارة المستودعات
    ("developer", "مطور"),      # دفع وفروع ومشاكل
    ("reporter", "مُبلِّغ"),     # قراءة وفتح مشاكل
    ("guest", "ضيف"),           # قراءة فقط
]
ORG_ROLE_VALUES = [r for r, _ in ORG_ROLES]


def _role_rank(role: str) -> int:
    return ORG_ROLE_VALUES.index(role) if role in ORG_ROLE_VALUES else -1


class User(AbstractUser):
    """مستخدم GitForge (كلمة المرور تُهشَّم بـ Argon2id تلقائياً)."""

    username = models.CharField(
        max_length=39, unique=True, validators=[USERNAME_VALIDATOR],
        verbose_name="اسم المستخدم",
    )
    email = models.EmailField(unique=True, verbose_name="البريد الإلكتروني")
    display_name = models.CharField(max_length=120, blank=True, verbose_name="الاسم الظاهر")
    bio = models.TextField(blank=True, verbose_name="نبذة")
    location = models.CharField(max_length=120, blank=True, verbose_name="الموقع")
    website = models.URLField(blank=True, verbose_name="الموقع الإلكتروني")
    is_verified = models.BooleanField(default=False, verbose_name="بريد موثق")
    # المصادقة الثنائية (TOTP)
    totp_enabled = models.BooleanField(default=False, verbose_name="TOTP مُفعل")
    totp_secret_encrypted = models.CharField(max_length=512, blank=True, editable=False)

    class Meta:
        verbose_name = "مستخدم"
        verbose_name_plural = "المستخدمون"

    @property
    def full_name(self) -> str:
        return self.display_name or self.get_full_name() or self.username

    def set_totp_secret(self, secret: str) -> None:
        self.totp_secret_encrypted = encrypt_text(secret)

    def get_totp_secret(self) -> str | None:
        if not self.totp_secret_encrypted:
            return None
        from apps.core.crypto import decrypt_text

        return decrypt_text(self.totp_secret_encrypted)

    def __str__(self) -> str:
        return f"@{self.username}"


class Organization(TimeStampedModel):
    """منظمة (مجموعة) تجمع مستودعات وأعضاء بأدوار متدرجة."""

    name = models.CharField(
        max_length=39, unique=True, validators=[USERNAME_VALIDATOR], verbose_name="المعرف"
    )
    display_name = models.CharField(max_length=120, blank=True, verbose_name="الاسم الظاهر")
    description = models.TextField(blank=True, verbose_name="الوصف")
    visibility = models.CharField(
        max_length=12, choices=[("public", "عام"), ("private", "خاص")],
        default="public", verbose_name="الظهور",
    )
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name="owned_orgs",
                              verbose_name="المالك المؤسس")
    avatar = models.ImageField(upload_to="avatars/", blank=True, null=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "منظمة"
        verbose_name_plural = "المنظمات"

    def __str__(self) -> str:
        return f"@{self.name}"

    def role_of(self, user: User) -> str | None:
        m = self.members.filter(user=user).first()
        return m.role if m else None

    def require_role(self, user: User, minimum: str) -> bool:
        """هل يملك المستخدم دوراً بدرجة كافية داخل المنظمة؟"""
        role = self.role_of(user)
        if user.is_staff or user == self.owner:
            return True
        return role is not None and _role_rank(role) >= _role_rank(minimum)


class OrgMembership(TimeStampedModel):
    """عضوية مستخدم في منظمة بدور محدد."""

    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="org_memberships")
    role = models.CharField(max_length=16, choices=ORG_ROLES, default="developer")

    class Meta:
        unique_together = [("org", "user")]
        verbose_name = "عضوية منظمة"
        verbose_name_plural = "عضويات المنظمات"

    def __str__(self) -> str:
        return f"{self.user} في {self.org} ({self.role})"


class SSHKey(TimeStampedModel):
    """مفتاح SSH عمومي للدفع/الجلب عبر SSH (يُحفظ بصمته SHA256)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="ssh_keys")
    name = models.CharField(max_length=64, verbose_name="اسم المفتاح")
    key_type = models.CharField(max_length=32, default="ssh-ed25519", verbose_name="النوع")
    key_data = models.TextField(verbose_name="محتوى المفتاح العمومي")
    fingerprint = models.CharField(max_length=64, unique=True, db_index=True)

    class Meta:
        unique_together = [("user", "name")]
        verbose_name = "مفتاح SSH"
        verbose_name_plural = "مفاتيح SSH"

    @staticmethod
    def fingerprint_of(key_b64: str) -> str:
        """بصمة SHA256 بصيغة OpenSSH (AAAAC3... → SHA256:xxxx)."""
        raw = base64.b64decode(key_b64 + "===")
        digest = hashlib.sha256(raw).digest()
        return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")

    def __str__(self) -> str:
        return f"{self.user}:{self.name}"


class AccessToken(TimeStampedModel):
    """توكن وصول شخصي (PAT) — يُخزَّن هش SHA256 فقط، ولا يمكن استعادته."""

    SCOPES = [
        ("repo", "كامل صلاحيات المستودعات"),
        ("repo:read", "قراءة المستودعات"),
        ("repo:write", "تعديل المستودعات (دفع/فروع)"),
        ("repo:admin", "إدارة المستودعات (حذف/إعدادات)"),
        ("issues", "المشاكل"),
        ("pulls", "طلبات الدمج"),
        ("admin:org", "إدارة المنظمات"),
        ("ci", "خطوط CI"),
        ("admin", "إدارة شاملة (مشرف)"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="access_tokens")
    name = models.CharField(max_length=64, verbose_name="اسم التوكن")
    token_hash = models.CharField(max_length=64, unique=True, db_index=True, editable=False)
    token_prefix = models.CharField(max_length=12, editable=False)  # للعرض فقط
    scopes = models.JSONField(default=list, blank=True, verbose_name="النطاقات")
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name="تنتهي في")
    last_used_at = models.DateTimeField(null=True, blank=True, editable=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "توكن وصول"
        verbose_name_plural = "توكنات الوصول"

    @classmethod
    def issue(cls, user: User, name: str, scopes=None, expires_at=None):
        """توليد توكن جديد؛ يُعاد النص الصريح مرة واحدة فقط."""
        token = new_token(settings.GITFORGE)
        obj = cls.objects.create(
            user=user, name=name,
            token_hash=sha256_hex(token.encode()),
            token_prefix=token[:8],
            scopes=scopes or ["repo", "issues", "pulls"],
            expires_at=expires_at,
        )
        return obj, token

    def matches(self, token: str) -> bool:
        from apps.core.crypto import constant_time_equals

        return constant_time_equals(self.token_hash, sha256_hex(token.encode()))

    def has_scopes(self, needed: list[str]) -> bool:
        if not needed:
            return True
        if "admin" in self.scopes:
            return True
        return any(s in self.scopes for s in needed)

    def __str__(self) -> str:
        return f"{self.name} ({self.token_prefix}…)"
