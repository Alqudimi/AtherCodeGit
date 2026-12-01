"""REST API لطلبات الدمج: إنشاء، مقارنة، مراجعات، دمج، إغلاق."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.core.models import ActivityEvent
from apps.core.permissions import audit
from apps.gitengine import browse, merge as merge_helpers
from apps.gitengine.models import GitRef
from apps.gitengine.repo import SqlRepo
from apps.notifications import services as notif
from apps.pulls.models import PullRequest, Review, ReviewComment
from apps.repos.api import _repo_or_404
from apps.webhooks.models import dispatch as dispatch_webhook

User = get_user_model()


class PRSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    labels = serializers.SerializerMethodField()
    approvals = serializers.SerializerMethodField()
    mergeable = serializers.SerializerMethodField()
    review_comments = serializers.SerializerMethodField()

    class Meta:
        model = PullRequest
        fields = [
            "id", "number", "title", "body", "state", "author", "source_branch",
            "target_branch", "labels", "approvals", "mergeable", "head_sha",
            "merge_commit_sha", "merge_method_used", "created_at", "updated_at",
            "merged_at", "closed_at", "review_comments",
        ]
        read_only_fields = ["id", "number", "created_at", "updated_at", "merged_at",
                            "closed_at", "merge_commit_sha", "merge_method_used", "head_sha"]

    def get_author(self, obj) -> str | None:
        return obj.author.username if obj.author else None

    def get_labels(self, obj) -> list[str]:
        return [l.name for l in obj.labels.all()]

    def get_approvals(self, obj) -> int:
        return obj.approvals_count()

    def get_review_comments(self, obj) -> int:
        return obj.review_comments.count()

    def get_mergeable(self, obj) -> dict | None:
        if obj.state != "open":
            return None
        sqlrepo = SqlRepo(obj.repo)
        try:
            target = GitRef.objects.get(repo=obj.repo, name=f"refs/heads/{obj.target_branch}")
            src_head = GitRef.objects.get(repo=obj.repo, name=f"refs/heads/{obj.source_branch}")
            ff = merge_helpers.can_fast_forward(sqlrepo, target.sha.encode(),
                                                src_head.sha.encode())
            return {"state": "clean", "fast_forward": bool(ff)}
        except Exception:
            try:
                # المصدر غير موجود بعد (فرع محذوف أو لم يُدفع)
                return {"state": "missing_source", "fast_forward": False}
            except Exception:
                return {"state": "unknown", "fast_forward": False}


class ReviewSerializer(serializers.ModelSerializer):
    reviewer = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ["id", "reviewer", "state", "body", "submitted_sha", "created_at"]
        read_only_fields = ["id", "created_at"]

    def get_reviewer(self, obj) -> str:
        return obj.reviewer.username


class ReviewCommentSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    outdated = serializers.SerializerMethodField()

    class Meta:
        model = ReviewComment
        fields = ["id", "author", "file_path", "line", "side", "body",
                  "in_reply_to", "resolved", "commit_sha", "outdated", "created_at"]
        read_only_fields = ["id", "commit_sha", "created_at"]

    def get_author(self, obj) -> str | None:
        return obj.author.username if obj.author else None

    def get_outdated(self, obj) -> bool:
        """قديمة = التزام التعليق ليس رأس الفرع المصدر الحالي."""
        head = self.context.get("source_head")
        return bool(obj.commit_sha and head and obj.commit_sha != head)


def _pr_line_anchor_ok(repo, pr, file_path: str, line: int, side: str) -> tuple[bool, str]:
    """تحقق أن (الملف، السطر، الطرف) مراساة صالحة في فرق الطلب الحالي."""
    sqlrepo = SqlRepo(repo)
    try:
        diff = browse.compare(sqlrepo, pr.target_branch, pr.source_branch, with_patch=True)
    except KeyError as exc:
        return False, str(exc)
    anchors = browse.patch_anchors(diff["diff"]["files"])
    entry = anchors.get(file_path)
    if entry is None:
        return False, f"الملف '{file_path}' ليس ضمن تغييرات هذا الطلب."
    lines = entry.get(side or "new", set())
    if line not in lines:
        return False, f"السطر {line} ليس ضمن أسطر الفرق للملف '{file_path}' (الطرف {side})."
    return True, ""


def _source_head(repo, pr) -> str | None:
    """شيف رأس الفرع المصدر الحالي (None إن سقط)."""
    try:
        return browse.resolve_ref(SqlRepo(repo), pr.source_branch)
    except KeyError:
        return None


def _propagate_outdated(data: list[dict]) -> list[dict]:
    """الردود ترث حالة «قديمة» من جذرها (البيانات مرتبة زمنياً فالجذر أولاً)."""
    by_id = {c["id"]: c for c in data}
    for c in data:
        if c["in_reply_to"] and c["in_reply_to"] in by_id:
            c["outdated"] = by_id[c["in_reply_to"]]["outdated"]
    return data


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pr_comments(request, owner: str, name: str, number: int):
    """تعليقات المراجعة السطرية: قائمة مسطحة (مع معرف الأب للردود) أو إنشاء."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    pr = repo.pull_requests.filter(number=number).first()
    if pr is None:
        return Response({"detail": "طلب الدمج غير موجود."}, status=404)

    if request.method == "GET":
        rows = pr.review_comments.select_related("author").order_by("created_at")
        data = _propagate_outdated(ReviewCommentSerializer(
            rows, many=True, context={"source_head": _source_head(repo, pr)}).data)
        return Response({
            "comments": data,
            "count": rows.count(),
            "outdated_count": sum(1 for c in data if c["outdated"]),
        })

    if not request.user.is_authenticated:
        return Response({"detail": "مطلوب تسجيل الدخول."}, status=401)
    if not repo.can_read(request.user):
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    body = (request.data.get("body") or "").strip()
    if not body:
        return Response({"detail": "نص التعليق مطلوب."}, status=400)

    # رد على تعليق جذر
    parent = None
    reply_to = request.data.get("in_reply_to")
    if reply_to:
        parent = pr.review_comments.filter(pk=reply_to).first()
        if parent is None:
            return Response({"detail": "التعليق الأب غير موجود."}, status=404)
        if parent.in_reply_to_id:
            parent = parent.in_reply_to  # الردود تلتصق بالجذر دائماً

    side = "new" if parent is None else parent.side
    file_path = request.data.get("file_path", "").strip() if parent is None else parent.file_path
    line = request.data.get("line") if parent is None else parent.line
    if parent is None:
        if not file_path:
            return Response({"detail": "مسار الملف مطلوب لتعليق سطري."}, status=400)
        try:
            line = int(line)
        except (TypeError, ValueError):
            return Response({"detail": "رقم السطر يجب أن يكون صحيحاً."}, status=400)
        ok, err = _pr_line_anchor_ok(repo, pr, file_path, line, side)
        if not ok:
            return Response({"detail": err}, status=400)

    # الالتزام الحالي للفرع المصدر (للتوثيق فقط)
    commit_sha = ""
    try:
        commit_sha = browse.resolve_ref(SqlRepo(repo), pr.source_branch)
    except KeyError:
        pass

    comment = ReviewComment.objects.create(
        pull_request=pr, author=request.user, file_path=file_path,
        line=line, side=side, body=body, commit_sha=commit_sha,
        in_reply_to=parent,
    )
    if parent is None:
        # حل الخيط: تعليم التعليق الجذر محلولاً يعلّم ردوده تلقائياً في العرض
        pass
    notif.notify_mentions(
        body, actor=request.user, verb="mentioned", repo=repo,
        subject_type="pull_request", subject_number=pr.number,
        title=pr.title, snippet=body, exclude=[request.user.username],
    )
    targets = [pr.author_id] if pr.author_id and pr.author_id != request.user.pk else []
    if parent and parent.author_id and parent.author_id != request.user.pk \
            and parent.author_id not in targets:
        targets.append(parent.author_id)
    notif.notify(targets, actor=request.user, verb="pr_line_comment", repo=repo,
                 subject_type="pull_request", subject_number=pr.number,
                 title=pr.title, snippet=f"{file_path}:{line} — {body[:200]}")
    audit("pr.line_comment", request.user, obj=pr, file=file_path, line=line, side=side)
    dispatch_webhook(repo, "pull_request_review_comment", {
        "action": "created", "repo": repo.slug, "number": pr.number,
        "file": file_path, "line": line, "side": side,
        "author": request.user.username, "body": body[:500],
        "timestamp": timezone.now().isoformat(),
    })
    return Response(ReviewCommentSerializer(comment).data, status=201)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def pr_comment_detail(request, owner: str, name: str, number: int, comment_id: int):
    """تعديل/حل/حذف تعليق سطري (الكاتب أو من يملك صلاحية كتابة)."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    pr = repo.pull_requests.filter(number=number).first()
    comment = pr.review_comments.filter(pk=comment_id).first() if pr else None
    if comment is None:
        return Response({"detail": "التعليق غير موجود."}, status=404)
    is_owner = comment.author_id == request.user.pk
    if request.method == "PATCH":
        if "resolved" in request.data:
            # الحل متاح لكاتب التعليق أو كاتب الطلب أو من يملك الكتابة
            if not (is_owner or pr.author_id == request.user.pk or repo.can_write(request.user)):
                return Response({"detail": "لا تملك الصلاحية."}, status=403)
            want = bool(request.data.get("resolved"))
            comment.resolved = want
            if want:
                comment.replies.update(resolved=True)
            else:
                comment.replies.update(resolved=False)
        if "body" in request.data:
            if not is_owner and not repo.can_write(request.user):
                return Response({"detail": "لا تملك الصلاحية."}, status=403)
            new_body = (request.data.get("body") or "").strip()
            if not new_body:
                return Response({"detail": "نص التعليق مطلوب."}, status=400)
            comment.body = new_body
        comment.save()
        return Response(ReviewCommentSerializer(
            comment, context={"source_head": _source_head(repo, pr)}).data)
    # DELETE
    if not (is_owner or repo.can_write(request.user)):
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    comment.delete()
    return Response({"deleted": True})


# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pr_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        qs = repo.pull_requests.all()
        state = request.query_params.get("state")
        if state in ("open", "closed", "merged"):
            qs = qs.filter(state=state)
        return Response({"pull_requests": PRSerializer(qs, many=True).data})
    if not request.user.is_authenticated:
        return Response({"detail": "مطلوب تسجيل الدخول."}, status=401)
    if not repo.can_write(request.user):
        return Response({"detail": "مطلوب صلاحية كتابة لفتح طلب دمج."}, status=403)
    source = request.data.get("source_branch", "").strip()
    target = request.data.get("target_branch", repo.default_branch).strip()
    title = request.data.get("title", "").strip()
    if not source or not title:
        return Response({"detail": "فرع المصدر والعنوان مطلوبان."}, status=400)
    if not GitRef.objects.filter(repo=repo, name=f"refs/heads/{source}").exists():
        return Response({"detail": f"فرع المصدر غير موجود: {source}"}, status=400)
    if not GitRef.objects.filter(repo=repo, name=f"refs/heads/{target}").exists():
        return Response({"detail": f"الفرع الهدف غير موجود: {target}"}, status=400)
    if source == target:
        return Response({"detail": "المصدر والهدف متطابقان."}, status=400)
    sqlrepo = SqlRepo(repo)
    try:
        head_sha = browse.resolve_ref(sqlrepo, source)
    except KeyError:
        head_sha = ""
    pr = PullRequest.objects.create(
        repo=repo, title=title, body=request.data.get("body", ""),
        author=request.user, source_branch=source, target_branch=target,
        head_sha=head_sha,
    )
    if request.data.get("labels"):
        from apps.issues.models import Label

        pr.labels.set(Label.objects.filter(repo=repo,
                                           name__in=request.data.get("labels")))
    notif.notify_mentions(
        pr.body or title, actor=request.user, verb="mentioned", repo=repo,
        subject_type="pull_request", subject_number=pr.number,
        title=pr.title, snippet=pr.body or title,
        exclude=[request.user.username],
    )
    from django.contrib.auth import get_user_model

    User = get_user_model()
    mentioned_ids = set(User.objects.filter(
        username__in=notif.mention_usernames(pr.body or "")).values_list("pk", flat=True))
    notif.notify(
        [i for i in notif.repo_audience(repo) if i not in mentioned_ids],
        actor=request.user, verb="pr_opened", repo=repo,
        subject_type="pull_request", subject_number=pr.number,
        title=pr.title, snippet=(pr.body or title)[:300],
    )
    ActivityEvent.objects.create(actor=request.user, event="pr_open", repository=repo,
                                 payload={"number": pr.number, "title": pr.title})
    dispatch_webhook(repo, "pull_request", {
        "action": "opened", "repo": repo.slug, "number": pr.number,
        "title": pr.title, "source": source, "target": target,
        "author": request.user.username, "timestamp": timezone.now().isoformat(),
    })
    return Response(PRSerializer(pr).data, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
def pr_detail(request, owner: str, name: str, number: int):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    pr = result.pull_requests.filter(number=number).first()
    if pr is None:
        return Response({"detail": "طلب الدمج غير موجود."}, status=404)
    sqlrepo = SqlRepo(result)
    try:
        diff = browse.compare(
            sqlrepo, pr.target_branch, pr.source_branch, with_patch=True
        )
    except KeyError as exc:
        diff = {"error": str(exc)}
    return Response({
        "pull_request": PRSerializer(pr).data,
        "reviews": ReviewSerializer(pr.reviews.select_related("reviewer"), many=True).data,
        "commits": diff.get("commits", []),
        "diff": diff.get("diff", {}),
    })


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def pr_update(request, owner: str, name: str, number: int):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    pr = result.pull_requests.filter(number=number).first()
    if pr is None:
        return Response({"detail": "طلب الدمج غير موجود."}, status=404)
    if pr.author != request.user and not result.can_write(request.user):
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    action = request.data.get("state")
    if action == "closed" and pr.state == "open":
        pr.state = "closed"
        pr.closed_at = timezone.now()
        notif.notify([pr.author_id], actor=request.user, verb="pr_closed",
                     repo=result, subject_type="pull_request",
                     subject_number=pr.number, title=pr.title)
        ActivityEvent.objects.create(actor=request.user, event="pr_close",
                                     repository=result, payload={"number": pr.number})
        dispatch_webhook(result, "pull_request", {
            "action": "closed", "repo": result.slug, "number": pr.number,
            "actor": request.user.username,
        })
    elif action == "open" and pr.state == "closed":
        pr.state = "open"
        pr.closed_at = None
    for field in ("title", "body"):
        if field in request.data:
            setattr(pr, field, request.data[field])
    pr.save()
    # تنظيم الطلب: تصنيفات/مسؤولون/محطة — بنفس منطق المشاكل
    from apps.issues.api import _apply_labels_assignees

    _apply_labels_assignees(pr, request.data, result)
    return Response(PRSerializer(pr).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def pr_review(request, owner: str, name: str, number: int):
    """إضافة مراجعة: approved / changes_requested / commented."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    pr = result.pull_requests.filter(number=number).first()
    if pr is None or pr.state != "open":
        return Response({"detail": "طلب الدمج غير موجود أو غير مفتوح."}, status=404)
    if not result.can_read(request.user) or request.user == pr.author:
        if request.user == pr.author:
            return Response({"detail": "لا يمكن مراجعة طلب دمج خاص بك."}, status=400)
        return Response({"detail": "لا تملك الصلاحية."}, status=403)
    state = request.data.get("state", "commented")
    if state not in ("approved", "changes_requested", "commented"):
        return Response({"detail": "حالة مراجعة غير صالحة."}, status=400)
    sqlrepo = SqlRepo(result)
    try:
        submitted = browse.resolve_ref(sqlrepo, pr.source_branch)
    except KeyError:
        submitted = ""
    Review.objects.create(
        pull_request=pr, reviewer=request.user, state=state,
        body=request.data.get("body", ""), submitted_sha=submitted,
    )
    review_verb = {"approved": "review_approved", "changes_requested": "review_changes"}
    notif.notify_mentions(
        request.data.get("body", ""), actor=request.user, verb="mentioned",
        repo=result, subject_type="pull_request", subject_number=pr.number,
        title=pr.title, snippet=request.data.get("body", ""),
        exclude=[request.user.username],
    )
    notif.notify([pr.author_id], actor=request.user,
                 verb=review_verb.get(state, "review_comment"),
                 repo=result, subject_type="pull_request",
                 subject_number=pr.number, title=pr.title,
                 snippet=request.data.get("body", ""))
    if state == "approved" and request.data.get("dismiss_stale", True):
        pass  # المراجعات القديمة تبقى كتاريخ؛ الموافقة = آخر حالة لكل مراجع
    dispatch_webhook(result, "pull_request", {
        "action": f"review_{state}", "repo": result.slug, "number": pr.number,
        "reviewer": request.user.username,
    })
    return Response(ReviewSerializer(pr.reviews.latest("created_at")).data, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def pr_merge(request, owner: str, name: str, number: int):
    """دمج طلب الطلب: تحقق المراجعات المطلوبة ثم دمج عبر merge.py."""
    result = _repo_or_404(owner, name, request.user, write=True)
    if isinstance(result, Response):
        return result
    repo = result
    pr = repo.pull_requests.filter(number=number).first()
    if pr is None:
        return Response({"detail": "طلب الدمج غير موجود."}, status=404)
    if pr.state != "open":
        return Response({"detail": f"طلب الدمج {pr.state} وليس مفتوحاً."}, status=400)

    # المراجعات المطلوبة (حماية الفرع الهدف)
    protection = next(
        (p for p in repo.branch_protections.all()
         if p.matches(f"refs/heads/{pr.target_branch}")),
        None,
    )
    if protection and protection.required_approvals > 0:
        last_by_reviewer: dict[int, str] = {}
        for review in pr.reviews.order_by("created_at"):
            last_by_reviewer[review.reviewer_id] = review.state
        approvals = sum(1 for s in last_by_reviewer.values() if s == "approved")
        if approvals < protection.required_approvals:
            return Response({
                "detail": f"مطلوب {protection.required_approvals} موافقة والمتوفر {approvals}.",
            }, status=400)

    sqlrepo = SqlRepo(repo)
    try:
        source_sha = browse.resolve_ref(sqlrepo, pr.source_branch)
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)
    method = request.data.get("method", "merge")
    if method not in ("merge", "fast_forward"):
        method = "merge"
    try:
        result_merge = merge_helpers.perform_merge(
            sqlrepo, f"refs/heads/{pr.target_branch}", source_sha,
            committer_name=request.user.username,
            committer_email=request.user.email or f"{request.user.username}@gitforge.local",
            message=request.data.get("commit_message"),
            method=method,
        )
    except merge_helpers.MergeConflictError as exc:
        return Response({"detail": str(exc), "mergeable": False}, status=409)
    except merge_helpers.MergeError as exc:
        return Response({"detail": str(exc)}, status=400)

    pr.state = "merged"
    pr.merged_at = timezone.now()
    pr.merged_by = request.user
    pr.merge_commit_sha = result_merge["merge_sha"]
    pr.merge_method_used = result_merge["method"] if "method" in result_merge \
        else ("fast_forward" if result_merge["fast_forward"] else "merge")
    pr.save()
    # إبطال كاش القراءات الثقيلة: الفرع الهدف تحرك وكائنات جديدة كُتبت
    from apps.gitengine import cache as gitcache

    gitcache.bump_repo(repo)
    notif.notify([pr.author_id], actor=request.user, verb="pr_merged",
                 repo=repo, subject_type="pull_request",
                 subject_number=pr.number, title=pr.title,
                 snippet=f"مدموج بـ {pr.merge_method_used}")
    ActivityEvent.objects.create(actor=request.user, event="pr_merge", repository=repo,
                                 payload={"number": pr.number,
                                          "merge_sha": result_merge["merge_sha"]})
    dispatch_webhook(repo, "pull_request", {
        "action": "merged", "repo": repo.slug, "number": pr.number,
        "merge_sha": result_merge["merge_sha"], "actor": request.user.username,
        "timestamp": timezone.now().isoformat(),
    })
    audit("pr.merge", request.user, obj=pr, repo=repo.slug,
          method=pr.merge_method_used)
    return Response({
        "merged": True, "merge_sha": result_merge["merge_sha"],
        "fast_forward": result_merge["fast_forward"], "method": pr.merge_method_used,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def pr_compare(request, owner: str, name: str, number: int):
    """مقارنة حية بين فرع المصدر والهدف (بدون إنشاء PR)."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    base = request.query_params.get("base")
    head = request.query_params.get("head")
    if base and head:
        pass
    else:
        pr = result.pull_requests.filter(number=number).first()
        if pr is None:
            return Response({"detail": "طلب الدمج غير موجود."}, status=404)
        base, head = pr.target_branch, pr.source_branch
    try:
        return Response(browse.compare(SqlRepo(result), base, head, with_patch=True))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)
