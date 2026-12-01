"""نماذج الويبهوك + آلية التسليم مع توقيع HMAC-SHA256 وإعادة المحاولة."""
from __future__ import annotations

import logging

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.crypto import encrypt_text, hmac_signature
from apps.core.models import TimeStampedModel
from apps.repos.models import Repository

logger = logging.getLogger("gitforge.webhooks")

EVENTS = [
    ("push", "دفعة"),
    ("repo", "مستودع"),
    ("issues", "مشاكل"),
    ("issue_comment", "تعليق مشكلة"),
    ("pull_request", "طلب دمج"),
    ("pipeline", "خط CI"),
    ("release", "إصدار"),
    ("fork", "تفريخ"),
    ("star", "نجمة"),
]
EVENT_VALUES = [e for e, _ in EVENTS]


class Webhook(TimeStampedModel):
    """ويبهوك مستودع: عنوان + سر + قائمة أحداث مشتركة."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="webhooks")
    url = models.URLField(max_length=500, verbose_name="عنوان الاستقبال")
    secret_encrypted = models.CharField(max_length=512, blank=True, editable=False)
    events = models.JSONField(default=list, verbose_name="الأحداث", help_text="[] = كل الأحداث")
    is_active = models.BooleanField(default=True)
    ssl_verify = models.BooleanField(default=True, verbose_name="التحقق من TLS")

    class Meta:
        verbose_name = "ويبهوك"
        verbose_name_plural = "الويبهوكات"

    def set_secret(self, secret: str) -> None:
        self.secret_encrypted = encrypt_text(secret) if secret else ""

    def get_secret(self) -> str:
        if not self.secret_encrypted:
            return ""
        from apps.core.crypto import decrypt_text

        return decrypt_text(self.secret_encrypted)

    def listens_to(self, event: str) -> bool:
        return not self.events or event in self.events

    def __str__(self) -> str:
        return f"{self.repo.name} → {self.url}"


class WebhookDelivery(TimeStampedModel):
    """محاولة تسليم واحدة (مع الحالة والمدة ورمز الاستجابة)."""

    webhook = models.ForeignKey(Webhook, on_delete=models.CASCADE, related_name="deliveries")
    event = models.CharField(max_length=32)
    payload = models.JSONField()
    request_headers = models.JSONField(default=dict, blank=True)
    response_status = models.PositiveIntegerField(null=True, blank=True)
    response_body = models.TextField(blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    ok = models.BooleanField(default=False)
    attempt = models.PositiveSmallIntegerField(default=1)
    next_retry_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["webhook", "created_at"]),
            models.Index(fields=["webhook", "ok"]),
            models.Index(fields=["webhook", "event"]),
        ]
        verbose_name = "تسليم ويبهوك"
        verbose_name_plural = "تسليمات الويبهوك"

    def __str__(self) -> str:
        return f"{self.event} → {self.webhook.url} ({'OK' if self.ok else 'FAIL'})"


def dispatch(repo: Repository, event: str, payload: dict) -> None:
    """أرسل حدثاً لكل الويبهوكات المشتركة (يعمل في خيط منفصل خفيف)."""
    hooks = Webhook.objects.filter(repo=repo, is_active=True)
    for hook in hooks:
        if hook.listens_to(event):
            _deliver_async(hook, event, payload, attempt=1)


def _deliver_async(hook: Webhook, event: str, payload: dict, attempt: int) -> None:
    import threading

    thread = threading.Thread(
        target=deliver, args=(hook.pk, event, payload, attempt), daemon=True
    )
    thread.start()


def deliver(hook_id: int, event: str, payload: dict, attempt: int = 1) -> None:
    """تنفيذ التسليم: توقيع + طلب POST + سجل + جدولة إعادة المحاولة."""
    import json as json_mod

    import requests
    from django.db import close_old_connections

    close_old_connections()
    hook = Webhook.objects.filter(pk=hook_id).first()
    if hook is None or not hook.is_active:
        return
    cfg = settings.GITFORGE
    body = json_mod.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "GitForge-Hookshot/1.0",
        "X-GitForge-Event": event,
        "X-GitForge-Delivery": f"{hook_id}-{payload.get('timestamp', '')}-{attempt}",
    }
    secret = hook.get_secret()
    if secret:
        headers["X-GitForge-Signature"] = hmac_signature(secret, body)

    start = timezone.now()
    ok, status, resp_body, duration = False, None, "", 0
    try:
        response = requests.post(
            hook.url, data=body, headers=headers,
            timeout=cfg["WEBHOOK_TIMEOUT"], verify=hook.ssl_verify,
        )
        status = response.status_code
        resp_body = response.text[:2000]
        ok = 200 <= status < 300
        duration = int((timezone.now() - start).total_seconds() * 1000)
    except requests.RequestException as exc:
        resp_body = str(exc)[:1000]
        duration = int((timezone.now() - start).total_seconds() * 1000)

    WebhookDelivery.objects.create(
        webhook=hook, event=event, payload=payload, request_headers=headers,
        response_status=status, response_body=resp_body,
        duration_ms=duration, ok=ok, attempt=attempt,
    )
    if not ok and attempt < cfg["WEBHOOK_MAX_RETRIES"]:
        logger.info("إعادة محاولة ويبهوك %s (محاولة %d)", hook.url, attempt + 1)
        close_old_connections()
        _deliver_async(hook, event, payload, attempt + 1)
    close_old_connections()
