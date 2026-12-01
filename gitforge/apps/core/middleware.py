"""وسائط GitForge: تحديد المعدل + وساطة تدقيق خفيفة."""
from __future__ import annotations

import logging
import time

from django.conf import settings

logger = logging.getLogger("gitforge.middleware")

# تخزين النافذة الانزلاقية في الذاكرة؛ للنشر المتعدد العمليات استخدم Redis
# عبر إعداد CACHES مع backend خارجي.
_buckets: dict[str, list[float]] = {}


def _hit(key: str, limit: int, window: float = 60.0) -> tuple[bool, int]:
    """يسجل طلباً ويعيد (مسموح؟، الأرسال المتاح)."""
    now = time.monotonic()
    bucket = [t for t in _buckets.get(key, ()) if now - t < window]
    if len(bucket) >= limit:
        _buckets[key] = bucket
        return False, 0
    bucket.append(now)
    _buckets[key] = bucket
    return True, limit - len(bucket)


class RateLimitMiddleware:
    """حدود معدل نافذة انزلاقية على مسارات API و Git والمصادقة."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.cfg = settings.GITFORGE

    def __call__(self, request):
        path = request.path
        if path.startswith("/admin/"):
            return self.get_response(request)

        if path.startswith("/git/"):
            limit, scope = self.cfg["RATE_LIMIT_GIT_PER_MIN"], "git"
        elif path.startswith("/api/v1/auth/") or path.startswith("/api/v1/users/login"):
            limit, scope = self.cfg["RATE_LIMIT_AUTH_PER_MIN"], "auth"
        else:
            limit, scope = self.cfg["RATE_LIMIT_API_PER_MIN"], "api"

        ident = request.META.get("REMOTE_ADDR", "0.0.0.0")
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            ident = f"u:{user.pk}"
        allowed, remaining = _hit(f"{scope}:{ident}", limit)
        if not allowed:
            from django.http import JsonResponse

            return JsonResponse(
                {"detail": "تم تجاوز حد الطلبات المسموح. أعد المحاولة لاحقاً."},
                status=429,
                headers={"Retry-After": "60"},
            )
        response = self.get_response(request)
        response.headers.setdefault("X-RateLimit-Limit", str(limit))
        response.headers.setdefault("X-RateLimit-Remaining", str(remaining))
        return response


class CORSMiddleware:
    """سماح CORS لواجهة AtherCodeGit الثابتة للاتصال بـ API الخادم.

    المصادر المسموحة من إعداد GITFORGE_CORS_ORIGINS (افتراضي: كل المصادر
    في وضع التطوير). تُدار طلبات OPTIONS المسبقة هنا مباشرة.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.META.get("HTTP_ORIGIN", "")
        response = None
        if request.method == "OPTIONS" and origin:
            from django.http import HttpResponse

            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)
        if origin:
            from django.conf import settings

            allowed = getattr(settings, "GITFORGE_CORS_ORIGINS", ["*"])
            if "*" in allowed or origin in allowed:
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Vary"] = "Origin"
            response.headers.setdefault(
                "Access-Control-Allow-Headers",
                "Authorization, Content-Type, X-GitForge-OTP, X-Requested-With",
            )
            response.headers.setdefault(
                "Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            )
        return response


class AuditMiddleware:
    """يسجل IP ووكيل المستخدم في الطلب ليستخدمهما سجل التدقيق."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.audit_ip = request.META.get(
            "HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "")
        ).split(",")[0].strip()
        request.audit_ua = request.META.get("HTTP_USER_AGENT", "")[:250]
        return self.get_response(request)
