"""REST API للإشعارات: قائمة، عدد غير المقروء، تعليم كمقروء."""
from __future__ import annotations

from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.notifications.models import Notification


def _serial(n: Notification) -> dict:
    return {
        "id": n.pk,
        "verb": n.verb,
        "actor": n.actor.username if n.actor else None,
        "repo": n.repo.slug if n.repo else None,
        "subject_type": n.subject_type,
        "subject_number": n.subject_number,
        "title": n.title,
        "snippet": n.snippet,
        "url": n.url,
        "is_read": n.is_read,
        "created_at": n.created_at,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def notifications_list(request):
    qs = request.user.notifications.select_related("actor", "repo")
    unread_only = request.query_params.get("unread") in ("1", "true")
    if unread_only:
        qs = qs.filter(is_read=False)
    try:
        limit = min(max(int(request.query_params.get("limit", 60)), 1), 200)
    except ValueError:
        limit = 60
    rows = list(qs[:limit])
    return Response({
        "notifications": [_serial(n) for n in rows],
        "unread_count": request.user.notifications.filter(is_read=False).count(),
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def unread_count(request):
    return Response({"unread_count": request.user.notifications.filter(is_read=False).count()})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def notifications_read(request):
    """علّم إشعارات كمقروءة: {ids: [...]} أو {all: true}."""
    if request.data.get("all"):
        updated = request.user.notifications.filter(is_read=False).update(
            is_read=True, read_at=timezone.now())
        return Response({"marked": updated})
    ids = request.data.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return Response({"detail": "المطلوب: قائمة ids أرقام أو all=true."}, status=400)
    updated = request.user.notifications.filter(pk__in=ids, is_read=False).update(
        is_read=True, read_at=timezone.now())
    return Response({"marked": updated})
