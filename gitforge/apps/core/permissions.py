"""صلاحيات DRF ومساعدات تدقيق مشتركة."""
from __future__ import annotations

from django.contrib.auth import get_user_model

from apps.core.models import AuditLog

User = get_user_model()


def audit(action: str, actor=None, *, obj=None, ip="", ua="", **meta) -> None:
    """تسجيل حدث تدقيق ببطء إدخال واحد."""
    AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        object_type=obj.__class__.__name__.lower() if obj is not None else "",
        object_id=str(getattr(obj, "pk", "") or ""),
        ip_address=ip or None,
        user_agent=ua or "",
        metadata=meta or {},
    )


class IsAuthenticatedOrReadOnly:
    pass  # مستخدم عبر صلاحيات DRF في كل تطبيق
