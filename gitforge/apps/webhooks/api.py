"""REST API للويبهوك: إدارة + سجل التسليمات + إعادة الإرسال."""
from __future__ import annotations

import secrets

from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.permissions import audit
from apps.repos.api import _repo_or_404
from apps.webhooks.models import Webhook, WebhookDelivery, deliver


class WebhookSerializer(serializers.ModelSerializer):
    class Meta:
        model = Webhook
        fields = ["id", "url", "events", "is_active", "ssl_verify", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_events(self, value) -> list[str]:
        if not isinstance(value, list):
            return []
        from apps.webhooks.models import EVENT_VALUES

        invalid = [e for e in value if e not in EVENT_VALUES]
        if invalid:
            raise serializers.ValidationError(f"أحداث غير معروفة: {invalid}")
        return value


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def webhooks_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        return Response({"webhooks": WebhookSerializer(repo.webhooks.all(), many=True).data})
    serializer = WebhookSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    hook = Webhook.objects.create(
        repo=repo, url=serializer.validated_data["url"],
        events=serializer.validated_data.get("events", []),
        ssl_verify=serializer.validated_data.get("ssl_verify", True),
    )
    secret = request.data.get("secret") or secrets.token_hex(32)
    hook.set_secret(secret)
    hook.save(update_fields=["secret_encrypted"])
    audit("webhook.create", request.user, obj=hook, repo=repo.slug)
    return Response({
        **WebhookSerializer(hook).data,
        "secret": secret,  # يظهر مرة واحدة عند الإنشاء فقط
    }, status=201)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def webhook_detail(request, owner: str, name: str, hook_id: int):
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    hook = result.webhooks.filter(pk=hook_id).first()
    if hook is None:
        return Response({"detail": "الويبهوك غير موجود."}, status=404)
    if request.method == "GET":
        deliveries = list(hook.deliveries.all()[:50])
        return Response({
            "webhook": WebhookSerializer(hook).data,
            "stats": {
                "total": hook.deliveries.count(),
                "ok": hook.deliveries.filter(ok=True).count(),
                "failed": hook.deliveries.filter(ok=False).count(),
            },
            "deliveries": [_delivery_summary(d) for d in deliveries],
        })
    if request.method == "PATCH":
        for field in ("url", "events", "is_active", "ssl_verify"):
            if field in request.data:
                setattr(hook, field, request.data[field])
        if request.data.get("secret"):
            hook.set_secret(request.data["secret"])
        hook.save()
        audit("webhook.update", request.user, obj=hook)
        return Response(WebhookSerializer(hook).data)
    hook.delete()
    audit("webhook.delete", request.user, obj=hook)
    return Response({"deleted": True})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def webhook_deliveries(request, owner: str, name: str, hook_id: int):
    """سجل تسليمات ويبهوك مع الحمولة الكاملة والترويسات — ترقيم + فلاتر + إحصاءات."""
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    hook = result.webhooks.filter(pk=hook_id).first()
    if hook is None:
        return Response({"detail": "الويبهوك غير موجود."}, status=404)
    try:
        limit = min(max(int(request.query_params.get("per_page", 20)), 1), 100)
        offset = max(int(request.query_params.get("offset", 0)), 0)
    except ValueError:
        return Response({"detail": "per_page/offset أرقام."}, status=400)
    qs = hook.deliveries.all()
    ok_filter = request.query_params.get("ok")
    if ok_filter == "1":
        qs = qs.filter(ok=True)
    elif ok_filter == "0":
        qs = qs.filter(ok=False)
    event_filter = request.query_params.get("event", "").strip()
    if event_filter:
        qs = qs.filter(event=event_filter)
    q = request.query_params.get("q", "").strip()
    if q:
        from django.db.models import Q as _Q

        qs = qs.filter(_Q(payload__icontains=q) | _Q(response_body__icontains=q))
    rows = list(qs[offset:offset + limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    from django.db.models import Avg

    agg = hook.deliveries.aggregate(avg_ms=Avg("duration_ms"))
    return Response({
        "count": hook.deliveries.count(),
        "has_more": has_more,
        "stats": {
            "total": hook.deliveries.count(),
            "ok": hook.deliveries.filter(ok=True).count(),
            "failed": hook.deliveries.filter(ok=False).count(),
            "avg_duration_ms": int(agg["avg_ms"] or 0),
            "filtered": qs.count(),
        },
        "deliveries": [
            {
                "id": d.pk, "event": d.event, "ok": d.ok, "attempt": d.attempt,
                "response_status": d.response_status, "response_body": d.response_body[:600],
                "duration_ms": d.duration_ms, "payload": d.payload,
                "request_headers": {k: v for k, v in (d.request_headers or {}).items()
                                    if k.startswith("X-GitForge")},
                "created_at": d.created_at,
            }
            for d in rows
        ],
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def webhook_delivery_detail(request, owner: str, name: str, hook_id: int, delivery_id: int):
    """تفاصيل تسليم كاملة: كل الترويسات + الرد الكامل + الحمولة."""
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    hook = result.webhooks.filter(pk=hook_id).first()
    if hook is None:
        return Response({"detail": "الويبهوك غير موجود."}, status=404)
    d = hook.deliveries.filter(pk=delivery_id).first()
    if d is None:
        return Response({"detail": "التسليم غير موجود."}, status=404)
    return Response({
        "delivery": {
            "id": d.pk, "event": d.event, "ok": d.ok, "attempt": d.attempt,
            "response_status": d.response_status, "response_body": d.response_body,
            "duration_ms": d.duration_ms, "payload": d.payload,
            "request_headers": d.request_headers or {},
            "created_at": d.created_at,
        },
        "webhook": {"id": hook.pk, "url": hook.url, "events": hook.events,
                    "is_active": hook.is_active, "ssl_verify": hook.ssl_verify},
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def webhook_deliveries_export(request, owner: str, name: str, hook_id: int):
    """تصدير سجل التسليمات كاملاً (حتى 2000 صف) بصيغة JSON أو CSV."""
    import csv

    from django.http import HttpResponse

    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    hook = result.webhooks.filter(pk=hook_id).first()
    if hook is None:
        return Response({"detail": "الويبهوك غير موجود."}, status=404)
    fmt = (request.query_params.get("format") or "json").lower()
    rows = hook.deliveries.all()[:2000]
    stamp = request.GET.get("stamp", "")
    if fmt == "csv":
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = \
            f'attachment; filename="deliveries-{hook_id}{stamp}.csv"'
        writer = csv.writer(resp)
        writer.writerow(["id", "event", "ok", "attempt", "response_status",
                         "duration_ms", "created_at", "payload_json"])
        for d in rows:
            writer.writerow([d.pk, d.event, int(d.ok), d.attempt, d.response_status,
                             d.duration_ms, d.created_at.isoformat(),
                             json_dumps(d.payload)])
        audit("webhook.export", request.user, obj=hook, format="csv", rows=len(rows))
        return resp
    resp = HttpResponse(
        json_dumps({"webhook": {"id": hook.pk, "url": hook.url},
                    "count": len(rows),
                    "deliveries": [
                        {"id": d.pk, "event": d.event, "ok": d.ok,
                         "attempt": d.attempt, "response_status": d.response_status,
                         "duration_ms": d.duration_ms, "payload": d.payload,
                         "created_at": d.created_at.isoformat()} for d in rows]}),
        content_type="application/json; charset=utf-8")
    resp["Content-Disposition"] = \
        f'attachment; filename="deliveries-{hook_id}{stamp}.json"'
    audit("webhook.export", request.user, obj=hook, format="json", rows=len(rows))
    return resp


def json_dumps(obj) -> str:
    import json as _json

    return _json.dumps(obj, ensure_ascii=False, default=str)


def _delivery_summary(d: WebhookDelivery) -> dict:
    return {
        "id": d.pk, "event": d.event, "ok": d.ok, "attempt": d.attempt,
        "response_status": d.response_status, "duration_ms": d.duration_ms,
        "created_at": d.created_at,
    }


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def webhook_redeliver(request, owner: str, name: str, hook_id: int, delivery_id: int):
    """أعد إرسال تسليم قديم بنفس الحمولة (مزامناً لمعرفة النتيجة فوراً)."""
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    hook = result.webhooks.filter(pk=hook_id).first()
    if hook is None:
        return Response({"detail": "الويبهوك غير موجود."}, status=404)
    delivery = hook.deliveries.filter(pk=delivery_id).first()
    if delivery is None:
        return Response({"detail": "التسليم غير موجود."}, status=404)
    deliver(hook.pk, delivery.event, delivery.payload, attempt=delivery.attempt + 1)
    new = hook.deliveries.order_by("-created_at").first()
    audit("webhook.redeliver", request.user, obj=hook, delivery=delivery_id)
    return Response({
        "redelivered": bool(new and new.pk != delivery.pk),
        "delivery": _delivery_summary(new) if new else None,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def webhook_test(request, owner: str, name: str, hook_id: int):
    """أرسل حدث ping تجريبي."""
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    hook = result.webhooks.filter(pk=hook_id).first()
    if hook is None:
        return Response({"detail": "الويبهوك غير موجود."}, status=404)
    from apps.webhooks.models import deliver

    from django.utils import timezone

    deliver(hook.pk, "ping", {
        "event": "ping", "repo": result.slug,
        "timestamp": timezone.now().isoformat(),
    })
    delivery = hook.deliveries.order_by("-created_at").first()
    return Response({"delivered": delivery.ok if delivery else False,
                     "status": delivery.response_status if delivery else None})
