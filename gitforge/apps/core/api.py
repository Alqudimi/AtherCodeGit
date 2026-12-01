"""نقاط API عامة: سجل النشاط وملف المستخدم العام.

تخدم الواجهة الأمامية AtherCodeGit ببيانات حقيقية 100% من قاعدة التحكم.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.core.models import ActivityEvent
from apps.repos.models import Repository

User = get_user_model()

EVENT_LABELS = {
    "push": "دفعة جديدة",
    "create_repo": "أنشأ مستودعاً",
    "delete_repo": "حذف مستودعاً",
    "fork": "فرّخ مستودعاً",
    "star": "أضاف نجمة",
    "issue_open": "فتح مشكلة",
    "issue_close": "أغلق مشكلة",
    "pr_open": "فتح طلب دمج",
    "pr_merge": "دمج طلب دمج",
    "pr_close": "أغلق طلب دمج",
    "release": "نشر إصداراً",
    "pipeline": "خط تكامل",
    "create_org": "أنشأ منظمة",
}


def _serialize_event(ev: ActivityEvent) -> dict:
    return {
        "id": ev.id,
        "event": ev.event,
        "label": EVENT_LABELS.get(ev.event, ev.event),
        "actor": ev.actor.username if ev.actor_id else None,
        "repo": ev.repository.slug if ev.repository_id else None,
        "org": ev.org.name if ev.org_id else None,
        "payload": ev.payload or {},
        "created_at": ev.created_at.isoformat(),
    }


def _visible_repos_q(user):
    """فلتر المستودعات المسموح بظهورها لهذا المستخدم."""
    if user and user.is_authenticated and user.is_staff:
        return Q()
    base = Q(visibility__in=["public", "internal"])
    if user and user.is_authenticated:
        owned = Q(owner_user=user) | Q(collaborators__user=user)
        orgs = Q(owner_org__members__user=user)
        base |= (owned | orgs) & ~Q(visibility="private")
    return base


@api_view(["GET"])
@permission_classes([AllowAny])
def activity_feed(request):
    """سجل النشاط: scope=user:<name> | repo:<owner/name> | mine | public."""
    scope = request.query_params.get("scope", "public")
    qs = ActivityEvent.objects.select_related("actor", "repository", "org")

    if scope.startswith("user:"):
        uname = scope.split(":", 1)[1]
        qs = qs.filter(actor__username=uname)
    elif scope.startswith("repo:"):
        full = scope.split(":", 1)[1]
        try:
            repo = Repository.objects.get(slug=full)
        except Repository.DoesNotExist:
            return Response({"detail": "المستودع غير موجود"}, status=status.HTTP_404_NOT_FOUND)
        if not repo.can_read(request.user):
            return Response({"detail": "غير مصرح"}, status=status.HTTP_403_FORBIDDEN)
        qs = qs.filter(repository=repo)
    elif scope == "mine" and request.user.is_authenticated:
        my_repos = Repository.objects.filter(
            Q(owner_user=request.user) | Q(collaborators__user=request.user)
        )
        qs = qs.filter(Q(actor=request.user) | Q(repository__in=my_repos))
    else:
        visible = Repository.objects.filter(_visible_repos_q(request.user))
        qs = qs.filter(Q(repository__in=visible) | Q(repository__isnull=True))

    try:
        limit = min(int(request.query_params.get("limit", 30)), 100)
    except ValueError:
        limit = 30
    events = [ _serialize_event(e) for e in qs[:limit] ]
    return Response({"events": events, "count": len(events)})


@api_view(["GET"])
@permission_classes([AllowAny])
def org_repos(request, name: str):
    """مستودعات منظمة الظاهرة لطالب العرض."""
    from apps.accounts.models import Organization

    org = Organization.objects.filter(name=name).first()
    if org is None:
        return Response({"detail": "المنظمة غير موجودة"}, status=status.HTTP_404_NOT_FOUND)
    if org.visibility == "private" and org.role_of(request.user) is None and not (request.user.is_authenticated and request.user.is_staff):
        return Response({"detail": "غير مصرح"}, status=status.HTTP_403_FORBIDDEN)
    repos = (
        Repository.objects.filter(owner_org=org, is_active=True)
        .filter(_visible_repos_q(request.user))
        .order_by("-updated_at")
    )
    return Response({
        "org": {"name": org.name, "display_name": org.display_name,
                "description": org.description, "visibility": org.visibility},
        "repos": [
            {
                "full_name": r.slug, "name": r.name, "description": r.description,
                "visibility": r.visibility, "stars_count": r.stars_count,
                "forks_count": r.forks_count, "open_issues_count": r.open_issues_count,
                "updated_at": r.updated_at.isoformat(),
            } for r in repos[:100]
        ],
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def user_profile(request, username: str):
    """ملف عام لأي مستخدم: بياناته الأساسية ومستودعاته الظاهرة لطالب العرض."""
    try:
        user = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response({"detail": "المستخدم غير موجود"}, status=status.HTTP_404_NOT_FOUND)

    repos = (
        Repository.objects.filter(Q(owner_user=user))
        .filter(_visible_repos_q(request.user))
        .order_by("-updated_at")
    )
    repos_data = [
        {
            "full_name": r.slug,
            "name": r.name,
            "description": r.description,
            "visibility": r.visibility,
            "stars_count": r.stars_count,
            "forks_count": r.forks_count,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in repos[:60]
    ]
    orgs = [
        {"name": m.org.name, "display_name": m.org.display_name, "role": m.role}
        for m in user.org_memberships.select_related("org").all()[:20]
    ]
    return Response({
        "username": user.username,
        "display_name": user.display_name or "",
        "bio": user.bio or "",
        "location": user.location or "",
        "website": user.website or "",
        "date_joined": user.date_joined.isoformat(),
        "is_staff": user.is_staff,
        "repos_count": repos.count(),
        "repos": repos_data,
        "orgs": orgs,
    })
