"""تحديد معدل DRF (إضافي فوق الوساطة)."""
from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle


class RoleBasedThrottle(SimpleRateThrottle):
    """حد معدل حسب هوية الطالب: مجهول/مستخدم/مشرف."""

    scope = "auth"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if request.user and request.user.is_authenticated:
            ident = f"u{request.user.pk}"
        if request.user and request.user.is_staff:
            return None  # المشرفون بلا حد
        return self.cache_format % {"scope": self.scope, "ident": ident}
