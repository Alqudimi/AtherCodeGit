"""REST API للمشاكل: قائمة/إنشاء/تعديل، تعليقات، تصنيفات، محطات."""
from __future__ import annotations

import itertools

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.core.models import ActivityEvent
from apps.core.permissions import audit
from apps.issues.models import Comment, Issue, Label, Milestone
from apps.notifications import services as notif
from apps.repos.api import _repo_or_404
from apps.webhooks.models import dispatch as dispatch_webhook

# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------
class LabelSerializer(serializers.ModelSerializer):
    class Meta:
        model = Label
        fields = ["id", "name", "color", "description"]
        read_only_fields = ["id"]

    def validate_color(self, value: str) -> str:
        value = value if value.startswith("#") else f"#{value}"
        import re

        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise serializers.ValidationError("اللون بصيغة hex مثل #0e8a16.")
        return value.lower()


class MilestoneSerializer(serializers.ModelSerializer):
    open_count = serializers.SerializerMethodField()
    closed_count = serializers.SerializerMethodField()

    class Meta:
        model = Milestone
        fields = ["id", "title", "description", "due_on", "state", "created_at",
                  "open_count", "closed_count"]
        read_only_fields = ["id", "created_at"]

    def get_open_count(self, obj) -> int:
        return getattr(obj, "open_count", None) if getattr(obj, "open_count", None) is not None \
            else obj.issues.filter(state="open").count()

    def get_closed_count(self, obj) -> int:
        return getattr(obj, "closed_count", None) if getattr(obj, "closed_count", None) is not None \
            else obj.issues.filter(state="closed").count()


class CommentSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["id", "author", "body", "edited", "created_at"]
        read_only_fields = ["id", "edited", "created_at"]

    def get_author(self, obj) -> str | None:
        return obj.author.username if obj.author else None


class IssueSerializer(serializers.ModelSerializer):
    labels = serializers.SerializerMethodField()
    assignees = serializers.SerializerMethodField()
    author = serializers.SerializerMethodField()
    milestone = serializers.SerializerMethodField()
    comments_count = serializers.SerializerMethodField()

    class Meta:
        model = Issue
        fields = [
            "id", "number", "title", "body", "state", "author", "labels",
            "assignees", "milestone", "comments_count", "created_at", "updated_at",
            "closed_at",
        ]
        read_only_fields = ["id", "number", "created_at", "updated_at", "closed_at"]

    def get_labels(self, obj) -> list[str]:
        return [l.name for l in obj.labels.all()]

    def get_assignees(self, obj) -> list[str]:
        return [u.username for u in obj.assignees.all()]

    def get_author(self, obj) -> str | None:
        return obj.author.username if obj.author else None

    def get_milestone(self, obj) -> str | None:
        return obj.milestone.title if obj.milestone else None

    def get_comments_count(self, obj) -> int:
        anno = getattr(obj, "comments_count_anno", None)
        return anno if anno is not None else obj.comments.count()


# ---------------------------------------------------------------------------
# قائمة + إنشاء
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def issues_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        qs = repo.issues.all()
        state = request.query_params.get("state")
        if state in ("open", "closed"):
            qs = qs.filter(state=state)
        label = request.query_params.get("labels")
        if label:
            qs = qs.filter(labels__name=label)
        assignee = request.query_params.get("assignee")
        if assignee:
            qs = qs.filter(assignees__username=assignee)
        milestone = request.query_params.get("milestone")
        if milestone:
            qs = qs.filter(milestone__title=milestone)
        q = request.query_params.get("q")
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(body__icontains=q))
        qs = qs.select_related("author", "milestone").prefetch_related("labels", "assignees") \
            .annotate(comments_count_anno=Count("comments"))
        return Response({"issues": IssueSerializer(qs, many=True).data})
    if not request.user.is_authenticated:
        return Response({"detail": "مطلوب تسجيل الدخول."}, status=401)
    if not repo.can_read(request.user):
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    serializer = IssueSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    issue = Issue.objects.create(
        repo=repo, title=serializer.validated_data["title"],
        body=serializer.validated_data.get("body", ""), author=request.user,
    )
    _apply_labels_assignees(issue, request.data, repo,
                            create_missing=repo.can_write(request.user))
    _notify_issue_opened(repo, issue, request)
    audit("issue.open", request.user, obj=issue, repo=repo.slug)
    ActivityEvent.objects.create(actor=request.user, event="issue_open", repository=repo,
                                 payload={"number": issue.number, "title": issue.title})
    dispatch_webhook(repo, "issues", {
        "action": "opened", "repo": repo.slug, "number": issue.number,
        "title": issue.title, "author": request.user.username,
        "timestamp": timezone.now().isoformat(),
    })
    return Response(IssueSerializer(issue).data, status=201)


def _apply_labels_assignees(issue, data, repo, create_missing: bool = False) -> None:
    """تطبيق أسماء التصنيفات/المسؤولين إن وُجدت.

    create_missing=True ينشئ التصنيفات غير الموجودة بألوان من لوحة ثابتة
    (تُستخدم عند فتح مشكلة من كاتب يملك صلاحية كتابة).
    """
    labels = data.get("labels")
    if isinstance(labels, list):
        names = [str(l).strip()[:64] for l in labels if str(l).strip()]
        existing = list(Label.objects.filter(repo=repo, name__in=names))
        if create_missing:
            palette = itertools.cycle(
                ["#0e8a16", "#d93f0b", "#1d76db", "#c2e0c6", "#f9d0c4", "#bfd4f2", "#fef2c0"])
            have = {l.name for l in existing}
            for name in names:
                if name not in have:
                    created = Label.objects.create(repo=repo, name=name,
                                                   color=next(palette))
                    existing.append(created)
                    have.add(name)
        issue.labels.set(existing)
    assignees = data.get("assignees")
    if isinstance(assignees, list):
        from django.contrib.auth import get_user_model

        users = get_user_model().objects.filter(username__in=[str(a) for a in assignees])
        issue.assignees.set(users)
    milestone_title = data.get("milestone")
    if milestone_title:
        milestone = Milestone.objects.filter(repo=repo, title=milestone_title).first()
        if milestone:
            issue.milestone = milestone
            issue.save(update_fields=["milestone"])


def _notify_issue_opened(repo, issue, request) -> None:
    """إشعار: المشكلة الجديدة → متابعون/مالك، المنشَر إليهم، المسؤولون."""
    body = issue.body or ""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    mentioned_ids = set(User.objects.filter(
        username__in=notif.mention_usernames(body)).values_list("pk", flat=True))
    audience_ids = [i for i in notif.repo_audience(repo) if i not in mentioned_ids]
    assignee_ids = list(issue.assignees.values_list("pk", flat=True))
    notif.notify_mentions(
        body, actor=request.user, verb="mentioned", repo=repo,
        subject_type="issue", subject_number=issue.number,
        title=issue.title, snippet=body, exclude=[request.user.username],
    )
    notif.notify(
        assignee_ids, actor=request.user, verb="assigned", repo=repo,
        subject_type="issue", subject_number=issue.number,
        title=issue.title, snippet=body,
    )
    notif.notify(
        [i for i in audience_ids if i not in assignee_ids],
        actor=request.user, verb="issue_opened",
        repo=repo, subject_type="issue", subject_number=issue.number,
        title=issue.title, snippet=body,
    )


@api_view(["GET", "PATCH"])
@permission_classes([AllowAny])
def issue_detail(request, owner: str, name: str, number: int):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    issue = repo.issues.filter(number=number).first()
    if issue is None:
        return Response({"detail": "المشكلة غير موجودة."}, status=404)

    if request.method == "GET":
        return Response({
            "issue": IssueSerializer(issue).data,
            "comments": CommentSerializer(issue.comments.all(), many=True).data,
        })
    # تعديل: الكاتب أو صلاحية كتابة
    if not (request.user.is_authenticated and
            (issue.author == request.user or repo.can_write(request.user))):
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    serializer = IssueSerializer(issue, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    old_state = issue.state
    for field, value in serializer.validated_data.items():
        setattr(issue, field, value)
    if serializer.validated_data.get("state") == "closed" and old_state == "open":
        issue.closed_at = timezone.now()
        issue.closed_by = request.user
        notif.notify(
            list(issue.assignees.values_list("pk", flat=True)) +
            [issue.author_id],
            actor=request.user, verb="issue_closed", repo=repo,
            subject_type="issue", subject_number=issue.number,
            title=issue.title,
        )
        ActivityEvent.objects.create(actor=request.user, event="issue_close",
                                     repository=repo, payload={"number": issue.number})
        dispatch_webhook(repo, "issues", {
            "action": "closed", "repo": repo.slug, "number": issue.number,
            "actor": request.user.username, "timestamp": timezone.now().isoformat(),
        })
    elif serializer.validated_data.get("state") == "open" and old_state == "closed":
        issue.closed_at = None
        issue.closed_by = None
    issue.save()
    _apply_labels_assignees(issue, request.data, repo)
    return Response(IssueSerializer(issue).data)


@api_view(["POST", "PATCH", "DELETE"])
@permission_classes([AllowAny])
def issue_comments(request, owner: str, name: str, number: int):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    issue = repo.issues.filter(number=number).first()
    if issue is None:
        return Response({"detail": "المشكلة غير موجودة."}, status=404)
    if request.method == "GET":
        return Response({"comments": CommentSerializer(issue.comments.all(), many=True).data})
    if not request.user.is_authenticated:
        return Response({"detail": "مطلوب تسجيل الدخول."}, status=401)
    if request.method == "POST":
        if not repo.can_read(request.user):
            return Response({"detail": "لا تملك الصلاحية."}, status=403)
        body = (request.data.get("body") or "").strip()
        if not body:
            return Response({"detail": "نص التعليق مطلوب."}, status=400)
        comment = Comment.objects.create(issue=issue, author=request.user, body=body)
        notif.notify_mentions(
            body, actor=request.user, verb="mentioned", repo=repo,
            subject_type="issue", subject_number=issue.number,
            title=issue.title, snippet=body, exclude=[request.user.username],
        )
        notif.notify(
            [issue.author_id] + list(issue.assignees.values_list("pk", flat=True)),
            actor=request.user, verb="comment_added", repo=repo,
            subject_type="issue", subject_number=issue.number,
            title=issue.title, snippet=body,
        )
        dispatch_webhook(repo, "issue_comment", {
            "action": "created", "repo": repo.slug, "issue_number": issue.number,
            "author": request.user.username, "body": body[:500],
        })
        return Response(CommentSerializer(comment).data, status=201)
    comment_id = request.data.get("id") if request.method == "PATCH" \
        else request.query_params.get("id")
    comment = issue.comments.filter(pk=comment_id).first()
    if comment is None:
        return Response({"detail": "التعليق غير موجود."}, status=404)
    if comment.author != request.user and not repo.can_write(request.user):
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    if request.method == "PATCH":
        comment.body = request.data.get("body", comment.body)
        comment.edited = True
        comment.save()
        return Response(CommentSerializer(comment).data)
    comment.delete()
    return Response({"deleted": True})


# ---------------------------------------------------------------------------
# تصنيفات ومحطات
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def labels_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        return Response({"labels": LabelSerializer(repo.labels.all(), many=True).data})
    if not repo.can_write(request.user):
        return Response({"detail": "مطلوب صلاحية كتابة."}, status=403)
    serializer = LabelSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    label, created = Label.objects.update_or_create(
        repo=repo, name=serializer.validated_data["name"],
        defaults={"color": serializer.validated_data["color"],
                  "description": serializer.validated_data.get("description", "")},
    )
    return Response(LabelSerializer(label).data, status=201 if created else 200)


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def milestones_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        rows = repo.milestones.annotate(
            open_count=Count("issues", filter=Q(issues__state="open")),
            closed_count=Count("issues", filter=Q(issues__state="closed")),
        )
        return Response({"milestones": MilestoneSerializer(rows, many=True).data})
    if not repo.can_write(request.user):
        return Response({"detail": "مطلوب صلاحية كتابة."}, status=403)
    serializer = MilestoneSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    milestone, created = Milestone.objects.update_or_create(
        repo=repo, title=serializer.validated_data["title"],
        defaults={"description": serializer.validated_data.get("description", ""),
                  "due_on": serializer.validated_data.get("due_on")},
    )
    return Response(MilestoneSerializer(milestone).data, status=201 if created else 200)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def label_detail(request, owner: str, name: str, label_id: int):
    """تعديل أو حذف تصنيف (صلاحية كتابة)."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    label = repo.labels.filter(pk=label_id).first()
    if label is None:
        return Response({"detail": "التصنيف غير موجود."}, status=404)
    if not repo.can_write(request.user):
        return Response({"detail": "مطلوب صلاحية كتابة."}, status=403)
    if request.method == "DELETE":
        label.delete()
        return Response({"deleted": True})
    serializer = LabelSerializer(label, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def milestone_detail(request, owner: str, name: str, milestone_id: int):
    """تعديل أو حذف أو إغلاق محطة (صلاحية كتابة)."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    milestone = repo.milestones.filter(pk=milestone_id).first()
    if milestone is None:
        return Response({"detail": "المحطة غير موجودة."}, status=404)
    if not repo.can_write(request.user):
        return Response({"detail": "مطلوب صلاحية كتابة."}, status=403)
    if request.method == "DELETE":
        milestone.delete()
        return Response({"deleted": True})
    serializer = MilestoneSerializer(milestone, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    if "state" in serializer.validated_data:
        milestone.state = serializer.validated_data["state"]
        milestone.save(update_fields=["state"])
        serializer.instance = milestone
    for field in ("title", "description", "due_on"):
        if field in serializer.validated_data:
            setattr(milestone, field, serializer.validated_data[field])
    milestone.save()
    return Response(MilestoneSerializer(milestone).data)
