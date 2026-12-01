"""REST API لتجمع التخزين: تقرير، ربط قواعد، فحص، حذف."""
from __future__ import annotations

from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.permissions import audit
from apps.storage import gitstore, pool
from apps.storage.models import ENGINE_CHOICES as _ENGINE_CHOICES
from apps.storage.models import StorageBackend

ENGINE_CHOICES = list(_ENGINE_CHOICES)


class BackendSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=64)
    engine = serializers.ChoiceField(choices=ENGINE_CHOICES)
    dsn = serializers.CharField(
        max_length=2048,
        help_text="DSN بصيغة SQLAlchemy مثل postgresql://user:pass@host:5432/db "
                  "أو مسار ملف sqlite",
    )
    max_bytes = serializers.IntegerField(required=False, allow_null=True, min_value=0,
                                         help_text="حد اختياري بالبايت (المثال 10GB = 10737418240)")
    priority = serializers.IntegerField(required=False, default=100)
    is_active = serializers.BooleanField(required=False, default=True)


def _human(n: int | None) -> str:
    if n is None:
        return "بلا حد"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return str(n)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def pool_report(request):
    """تقرير كامل: لكل قاعدة الحد/المستخدم/المتبقي + المجموع الكلي."""
    summary = pool.pool_summary()
    for b in summary["backends"]:
        b["limit_human"] = _human(b["limit_bytes"])
        b["used_human"] = _human(b["used_bytes"])
        b["free_human"] = _human(b["free_bytes"]) if b["free_bytes"] is not None else "بلا حد"
    if summary["total_limit_bytes"] is not None:
        summary["total_limit_human"] = _human(summary["total_limit_bytes"])
        summary["total_free_human"] = _human(summary["total_free_bytes"])
    return Response(summary)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def backend_create(request):
    """عرض القواعد الموصولة / ربط قاعدة جديدة مع اختبار الاتصال فوراً."""
    if request.method == "GET":
        return Response(pool.pool_summary())
    if not request.user.is_staff:
        return Response({"detail": "إضافة قواعد تخزين للمشرفين فقط."}, status=403)
    serializer = BackendSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    backend = StorageBackend(
        name=data["name"], engine=data["engine"],
        max_bytes=data.get("max_bytes"),
        priority=data.get("priority", 100),
        is_active=data.get("is_active", True),
    )
    backend.set_dsn(data["dsn"])
    # اختبار اتصال فوري + إنشاء الجدول
    try:
        engine = gitstore.connect(backend.engine, backend.get_dsn())
        gitstore.ensure_schema(engine)
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except gitstore.BackendConnectionError as exc:
        return Response({"detail": f"فشل الاتصال بالقاعدة: {exc}"}, status=400)
    backend.health = "ok"
    backend.save()
    pool.forget_engine(backend.pk)
    audit("storage.backend_add", request.user, obj=backend, engine=backend.engine,
          limit=backend.effective_limit)
    return Response({
        "id": backend.pk, "name": backend.name, "engine": backend.engine,
        "max_bytes": backend.effective_limit, "health": backend.health,
        "note": "تم الاتصال وتهيئة جدول الكائنات بنجاح.",
    }, status=201)


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def backend_detail(request, backend_id: int):
    if not request.user.is_staff:
        return Response({"detail": "للمشرفين فقط."}, status=403)
    backend = StorageBackend.objects.filter(pk=backend_id).first()
    if backend is None:
        return Response({"detail": "القاعدة غير موجودة."}, status=404)
    if request.method == "PATCH":
        if "max_bytes" in request.data:
            backend.max_bytes = request.data["max_bytes"] or None
        if "is_active" in request.data:
            backend.is_active = bool(request.data["is_active"])
        if "priority" in request.data:
            backend.priority = int(request.data["priority"])
        if request.data.get("dsn"):
            backend.set_dsn(request.data["dsn"])
        if request.data.get("name"):
            backend.name = request.data["name"]
        backend.save()
        pool.forget_engine(backend.pk)
        audit("storage.backend_update", request.user, obj=backend)
    return Response({
        "id": backend.pk, "name": backend.name, "engine": backend.engine,
        "is_active": backend.is_active, "priority": backend.priority,
        "limit_bytes": backend.effective_limit,
        "used_bytes": backend.used_bytes, "objects_count": backend.objects_count,
        "health": backend.health, "last_error": backend.last_error,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def backend_probe(request, backend_id: int):
    """قياس الحجم الفعلي للقاعدة (pg_database_size أو ما يعادله)."""
    if not request.user.is_staff:
        return Response({"detail": "للمشرفين فقط."}, status=403)
    backend = StorageBackend.objects.filter(pk=backend_id).first()
    if backend is None:
        return Response({"detail": "القاعدة غير موجودة."}, status=404)
    result = pool.probe_backend(backend)
    return Response(result)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def backend_delete(request, backend_id: int):
    """فصل قاعدة (لا تُحذف بياناتها إذا احتوت كائنات — يجب نقلها أولاً)."""
    if not request.user.is_staff:
        return Response({"detail": "للمشرفين فقط."}, status=403)
    backend = StorageBackend.objects.filter(pk=backend_id).first()
    if backend is None:
        return Response({"detail": "القاعدة غير موجودة."}, status=404)
    if backend.index_entries.exists():
        return Response({
            "detail": "القاعدة تحتوي كائنات مخزنة. انقل المستودعات أو احذفها أولاً.",
            "objects_count": backend.objects_count,
        }, status=409)
    name = backend.name
    backend.delete()
    pool.forget_engine(backend_id)
    audit("storage.backend_remove", request.user, backend=name)
    return Response({"deleted": True, "name": name})
