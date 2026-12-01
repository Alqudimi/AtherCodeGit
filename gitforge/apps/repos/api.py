"""REST API للمستودعات والفروع والالتزامات والمحتوى والإصدارات والبحث."""
from __future__ import annotations

from django.conf import settings
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import StoragePoolFullError
from apps.core.models import ActivityEvent
from apps.core.permissions import audit
from apps.gitengine import blame as blame_mod
from apps.gitengine import browse, cache as gitcache, stats
from apps.gitengine.codesearch import search_repo
from apps.gitengine.models import BranchProtection, GitRef
from apps.gitengine.repo import SqlRepo
from apps.gitengine.signals import repo_created, repo_deleted
from apps.notifications import services as notif
from apps.repos.models import Collaborator, Release, Repository, Star, Watch
from apps.storage import pool

# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------
class RepoSerializer(serializers.ModelSerializer):
    owner = serializers.SerializerMethodField()
    clone_url_http = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    fork_parent = serializers.SerializerMethodField()

    class Meta:
        model = Repository
        fields = [
            "id", "name", "full_name", "owner", "description", "visibility",
            "default_branch", "topics", "homepage", "forks_count",
            "stars_count", "open_issues_count", "size_bytes", "created_at",
            "updated_at", "clone_url_http", "permissions", "storage_backend",
            "fork_parent",
        ]
        read_only_fields = ["id", "forks_count", "stars_count", "open_issues_count",
                            "size_bytes", "created_at", "updated_at"]

    def get_owner(self, obj) -> str:
        return obj.owner_name

    def get_full_name(self, obj) -> str:
        return obj.slug

    def get_fork_parent(self, obj) -> str | None:
        return obj.fork_parent.slug if (obj.fork_parent and obj.fork_parent.is_active) \
            else None

    def get_clone_url_http(self, obj) -> str:
        return obj.clone_url_http()

    def get_permissions(self, obj) -> dict:
        user = self.context["request"].user
        return {
            "read": obj.can_read(user),
            "write": obj.can_write(user),
            "admin": obj.can_admin(user),
        }

    def validate_storage_backend(self, value):
        if value is not None and not value.is_active:
            raise serializers.ValidationError("قاعدة التخزين غير نشطة.")
        return value

    def validate_topics(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("الموضوعات قائمة نصوص.")
        return [str(t)[:50].lower() for t in value][:20]

    def validate_visibility(self, value):
        if value not in ("public", "internal", "private"):
            raise serializers.ValidationError("قيمة ظهور غير صالحة.")
        return value


class CollaboratorSerializer(serializers.Serializer):
    username = serializers.CharField()
    role = serializers.ChoiceField(choices=[(r, r) for r in
                                            ("admin", "maintain", "push", "pull")])


class BranchProtectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BranchProtection
        fields = ["id", "pattern", "allow_force_push", "allow_deletion",
                  "required_approvals", "dismiss_stale_reviews"]
        read_only_fields = ["id"]


class ReleaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Release
        fields = ["id", "tag_name", "name", "body", "draft", "prerelease",
                  "commit_sha", "created_at"]
        read_only_fields = ["id", "commit_sha", "created_at"]


# ---------------------------------------------------------------------------
# أدوات مشتركة
# ---------------------------------------------------------------------------
def _repo_or_404(owner: str, name: str, user, *, write=False, admin=False) -> Response | Repository:
    """يجلب المستودع ويفحص الصلاحية؛ يعيد Response خطأ أو كائن Repository."""
    repo = Repository.objects.filter(
        (Q(owner_org__name=owner) | Q(owner_user__username=owner)) & Q(name=name),
        is_active=True,
    ).select_related("owner_user", "owner_org", "storage_backend").first()
    if repo is None:
        return Response({"detail": "المستودع غير موجود."}, status=404)
    if admin and not repo.can_admin(user):
        return Response({"detail": "مطلوب صلاحية إدارة."}, status=403)
    elif write and not repo.can_write(user):
        return Response({"detail": "مطلوب صلاحية كتابة."}, status=403)
    elif not repo.can_read(user):
        return Response({"detail": "لا تملك صلاحية قراءة."}, status=403)
    return repo


def _sqlrepo(repo) -> SqlRepo:
    return SqlRepo(repo)


# ---------------------------------------------------------------------------
# مستودعات
# ---------------------------------------------------------------------------
class RepoListCreateView(ListCreateAPIView):
    """قائمة مستودعاتي/العامة + إنشاء مستودع جديد."""
    serializer_class = RepoSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Repository.objects.filter(is_active=True).select_related(
            "owner_user", "owner_org", "storage_backend")
        visibility = self.request.query_params.get("visibility")
        if visibility in ("public", "internal", "private"):
            qs = qs.filter(visibility=visibility)
        type_ = self.request.query_params.get("type", "mine")
        if type_ == "public":
            return qs.filter(visibility="public").order_by("-updated_at")
        if not user.is_authenticated:
            return Repository.objects.none()
        if user.is_staff and type_ == "all":
            return qs.order_by("-updated_at")
        owner_ids = [r.id for r in qs if r.can_read(user)]
        return qs.filter(id__in=owner_ids).order_by("-updated_at")

    def create(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return Response({"detail": "مطلوب تسجيل الدخول."}, status=401)
        data = dict(request.data)
        org_name = data.pop("org", None)
        data["name"] = str(data.get("name", "")).strip()
        serializer = RepoSerializer(data=data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        # تحديد المالك أولاً (مستخدم أو منظمة) قبل الحفظ
        owner_org = None
        if org_name:
            from apps.accounts.models import Organization

            owner_org = Organization.objects.filter(name=org_name).first()
            if owner_org is None or not owner_org.require_role(request.user, "maintainer"):
                return Response({"detail": "لا تملك صلاحية إنشاء مستودع في هذه المنظمة."},
                                status=403)
        repo = Repository(
            name=validated["name"],
            description=validated.get("description", ""),
            visibility=validated.get("visibility", "public"),
            default_branch=validated.get("default_branch", "main"),
            topics=validated.get("topics", []),
            homepage=validated.get("homepage", ""),
            owner_user=None if owner_org else request.user,
            owner_org=owner_org,
        )
        backend_id = data.get("storage_backend")
        if backend_id:
            try:
                wanted = int(backend_id)
            except (TypeError, ValueError):
                wanted = None
            if wanted:
                repo.storage_backend = next(
                    (b for b in pool.active_backends() if b.pk == wanted), None)
        try:
            repo.save()
        except Exception as exc:
            return Response({"detail": f"فشل إنشاء المستودع: {exc}"}, status=400)
        repo_created.send(sender=Repository, repo=repo, user=request.user)
        audit("repo.create", request.user, obj=repo, ip=request.audit_ip)
        out = RepoSerializer(repo, context={"request": request})
        return Response(out.data, status=status.HTTP_201_CREATED)


class RepoDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = RepoSerializer

    def get_object(self):
        result = _repo_or_404(self.kwargs["owner"], self.kwargs["name"], self.request.user)
        if isinstance(result, Response):
            from rest_framework.exceptions import APIException

            class _Http(APIException):
                status_code = result.status_code

            raise _Http(result.data.get("detail", "خطأ"))
        return result

    def update(self, request, *args, **kwargs):
        repo = self.get_object()
        if not repo.can_admin(request.user):
            return Response({"detail": "مطلوب صلاحية إدارة."}, status=403)
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        repo = serializer.save()
        audit("repo.update", self.request.user, obj=repo)

    def destroy(self, request, *args, **kwargs):
        repo = self.get_object()
        if not repo.can_admin(request.user):
            return Response({"detail": "مطلوب صلاحية إدارة للحذف."}, status=403)
        slug = repo.slug
        freed = pool.delete_repo_objects(repo)
        repo.is_active = False
        repo.save(update_fields=["is_active"])
        repo_deleted.send(sender=Repository, repo=repo, user=request.user, name=slug)
        audit("repo.delete", request.user, obj=repo, slug=slug, freed_bytes=freed)
        return Response({"detail": "تم الحذف.", "freed_bytes": freed})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def fork_repo(request, owner: str, name: str):
    """تفريخ مستودع: نسخة مستقلة، والكائنات تُنسخ عند الطلب إلى تجمعك."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    src = result
    # اسم فريد عند المفترخ (مثل GitHub): name، name-1، name-2...
    candidate = base = name
    i = 1
    while Repository.objects.filter(
        owner_user=request.user, owner_org=None, name=candidate, is_active=True,
    ).exists():
        candidate = f"{base}-{i}"
        i += 1
        if i > 50:
            return Response({"detail": "تعذر توليد اسم فريد للتفريخ."}, status=400)
    fork = Repository(
        name=candidate, description=src.description, visibility=src.visibility,
        default_branch=src.default_branch, fork_parent=src,
        owner_user=request.user,
    )
    try:
        fork.save()
    except Exception as exc:
        return Response({"detail": f"فشل التفريخ: {exc}"}, status=400)
    Repository.objects.filter(pk=src.pk).update(forks_count=src.forks_count + 1)
    # انسخ الفروع الافتراضية إن وُجدت
    if src.refs.exists():
        default = src.refs.filter(name=f"refs/heads/{src.default_branch}").first()
        if default:
            GitRef.objects.create(repo=fork, name=default.name, sha=default.sha,
                                  peeled=default.peeled)
    # انسخ كائنات Git فعلياً إلى تجمع المفترِخ (جعل clone يعمل فوراً)
    try:
        copied = pool.copy_repo_objects(src, fork)
        from apps.storage.models import GitObjectIndex

        Repository.objects.filter(pk=fork.pk).update(
            size_bytes=sum(GitObjectIndex.objects.filter(repo=fork)
                           .values_list("size", flat=True)))
        gitcache.bump_repo(fork)
    except Exception as exc:
        # تراجع كامل: نظّف الكائنات المنسوخة وألغِ التفريخ
        try:
            pool.delete_repo_objects(fork)
        except Exception:
            pass
        fork.is_active = False
        fork.save(update_fields=["is_active"], skip_clean=True)
        Repository.objects.filter(pk=src.pk).update(
            forks_count=max(0, src.forks_count))
        return Response({"detail": f"فشل نسخ كائنات المستودع أثناء التفريخ: {exc}"},
                        status=400)
    if src.owner_user_id:
        notif.notify([src.owner_user_id], actor=request.user, verb="repo_forked",
                     repo=fork, subject_type="repo",
                     title=f"{fork.slug} ← من {src.slug}")
    ActivityEvent.objects.create(actor=request.user, event="fork", repository=fork,
                                 payload={"fork_of": src.slug})
    audit("repo.fork", request.user, obj=fork, fork_of=src.slug, objects_copied=copied)
    return Response(RepoSerializer(fork, context={"request": request}).data,
                    status=status.HTTP_201_CREATED)


@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def star_repo(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "POST":
        _, created = Star.objects.get_or_create(repo=repo, user=request.user)
        count = Star.objects.filter(repo=repo).count()
        Repository.objects.filter(pk=repo.pk).update(stars_count=count)
        if created and repo.owner_user_id:
            notif.notify([repo.owner_user_id], actor=request.user, verb="repo_starred",
                         repo=repo, subject_type="repo", title=repo.slug)
        return Response({"starred": True, "created": created, "stars_count": count})
    deleted, _ = Star.objects.filter(repo=repo, user=request.user).delete()
    count = Star.objects.filter(repo=repo).count()
    Repository.objects.filter(pk=repo.pk).update(stars_count=count)
    return Response({"starred": False, "deleted": bool(deleted), "stars_count": count})


@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def watch_repo(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "POST":
        Watch.objects.get_or_create(repo=repo, user=request.user)
        return Response({"watching": True, "watchers": repo.watchers.count()})
    deleted, _ = Watch.objects.filter(repo=repo, user=request.user).delete()
    return Response({"watching": False, "deleted": bool(deleted)})


# ---------------------------------------------------------------------------
# المتعاونون وحماية الفروع
# ---------------------------------------------------------------------------
@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
def collaborators(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        return Response({"collaborators": [
            {"user": c.user.username, "role": c.role}
            for c in repo.collaborators.select_related("user")
        ]})
    if not repo.can_admin(request.user):
        return Response({"detail": "مطلوب صلاحية إدارة."}, status=403)
    if request.method == "POST":
        serializer = CollaboratorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.filter(
            username=serializer.validated_data["username"]).first()
        if user is None:
            return Response({"detail": "المستخدم غير موجود."}, status=404)
        obj, created = Collaborator.objects.update_or_create(
            repo=repo, user=user, defaults={"role": serializer.validated_data["role"]}
        )
        if created:
            notif.notify([user.pk], actor=request.user, verb="collaborator_added",
                         repo=repo, subject_type="repo", title=repo.slug,
                         snippet=f"الدور: {obj.role}")
        audit("repo.collaborator_set", request.user, obj=repo, member=user.username,
              role=obj.role)
        return Response({"detail": "تم الحفظ."}, status=201 if created else 200)
    username = request.query_params.get("username", "")
    deleted, _ = repo.collaborators.filter(user__username=username).delete()
    audit("repo.collaborator_remove", request.user, obj=repo, member=username)
    return Response({"detail": "تمت الإزالة." if deleted else "غير موجود."})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def branch_protections(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    repo = result
    if request.method == "GET":
        serializer = BranchProtectionSerializer(repo.branch_protections.all(), many=True)
        return Response({"protections": serializer.data})
    serializer = BranchProtectionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    obj, created = BranchProtection.objects.update_or_create(
        repo=repo, pattern=serializer.validated_data["pattern"],
        defaults={k: v for k, v in serializer.validated_data.items() if k != "pattern"},
    )
    audit("repo.branch_protect", request.user, obj=repo, pattern=obj.pattern)
    return Response(BranchProtectionSerializer(obj).data, status=201 if created else 200)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def branch_protection_delete(request, owner: str, name: str, pk: int):
    result = _repo_or_404(owner, name, request.user, admin=True)
    if isinstance(result, Response):
        return result
    deleted, _ = BranchProtection.objects.filter(repo=result, pk=pk).delete()
    return Response({"deleted": bool(deleted)})


# ---------------------------------------------------------------------------
# Git API: فروع / وسوم / التزامات / شجرة / محتوى / مقارنة
# ---------------------------------------------------------------------------
@api_view(["GET"])
def branches(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    rows = repo.refs.filter(name__startswith="refs/heads/").order_by("name")
    return Response({"branches": [
        {"name": r.name.removeprefix("refs/heads/"), "sha": r.sha,
         "is_default": r.name == f"refs/heads/{repo.default_branch}"}
        for r in rows
    ]})


@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def branch_ops(request, owner: str, name: str):
    """إنشاء فرع من مرجع موجود، أو حذفه (مع احترام الحماية)."""
    result = _repo_or_404(owner, name, request.user, write=True)
    if isinstance(result, Response):
        return result
    repo = result
    sqlrepo = _sqlrepo(repo)
    branch = request.data.get("branch", "") if request.method == "POST" \
        else request.query_params.get("branch", "")
    ref_name = f"refs/heads/{branch}"
    if request.method == "POST":
        from_sha = browse.resolve_ref(sqlrepo, request.data.get("from", repo.default_branch))
        if GitRef.objects.filter(repo=repo, name=ref_name).exists():
            return Response({"detail": "الفرع موجود مسبقاً."}, status=400)
        protection = next((p for p in repo.branch_protections.all() if p.matches(ref_name)), None)
        if protection and not protection.allow_force_push:
            return Response({"detail": "لا يمكن إنشاء فرع محمي مسبقاً عبر API."}, status=403)
        GitRef.objects.create(repo=repo, name=ref_name, sha=from_sha)
        audit("repo.branch_create", request.user, obj=repo, branch=branch)
        gitcache.bump_repo(repo)
        return Response({"branch": branch, "sha": from_sha}, status=201)
    # حذف
    protection = next((p for p in repo.branch_protections.all() if p.matches(ref_name)), None)
    if protection and not protection.allow_deletion:
        return Response({"detail": "الفرع محمي: الحذف غير مسموح."}, status=403)
    if ref_name == f"refs/heads/{repo.default_branch}":
        return Response({"detail": "لا يمكن حذف الفرع الافتراضي."}, status=400)
    deleted, _ = GitRef.objects.filter(repo=repo, name=ref_name).delete()
    if not deleted:
        return Response({"detail": "الفرع غير موجود."}, status=404)
    audit("repo.branch_delete", request.user, obj=repo, branch=branch)
    gitcache.bump_repo(repo)
    return Response({"deleted": True})


@api_view(["GET"])
def tags(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    rows = result.refs.filter(name__startswith="refs/tags/").order_by("name")
    return Response({"tags": [
        {"name": r.name.removeprefix("refs/tags/"), "sha": r.sha, "peeled": r.peeled or None}
        for r in rows
    ]})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_tag(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user, write=True)
    if isinstance(result, Response):
        return result
    repo = result
    sqlrepo = _sqlrepo(repo)
    tag_name = request.data.get("name", "").strip()
    if not tag_name:
        return Response({"detail": "اسم الوسم مطلوب."}, status=400)
    ref_name = f"refs/tags/{tag_name}"
    if GitRef.objects.filter(repo=repo, name=ref_name).exists():
        return Response({"detail": "الوسم موجود."}, status=400)
    try:
        sha = browse.resolve_ref(sqlrepo, request.data.get("target", repo.default_branch))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)
    GitRef.objects.create(repo=repo, name=ref_name, sha=sha)
    audit("repo.tag_create", request.user, obj=repo, tag=tag_name)
    gitcache.bump_repo(repo)
    return Response({"tag": tag_name, "sha": sha}, status=201)


def _ck(*parts) -> str:
    """مفتاح كاش مضغوط آمن من مدخلات المستخدم."""
    import hashlib

    joined = "|".join(str(p)[:180] for p in parts)
    if len(joined) > 400:
        joined += "#" + hashlib.sha1(joined.encode()).hexdigest()[:16]
    return joined


@api_view(["GET"])
def commits_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    limit = min(int(request.query_params.get("per_page", 30)), 100)
    offset = max(int(request.query_params.get("offset", 0)), 0)
    ref = request.query_params.get("sha") or request.query_params.get("ref") \
        or result.default_branch
    path = request.query_params.get("path")
    try:
        rows = gitcache.cached_read(
            result, "commits", _ck(ref, limit, offset, path),
            lambda: browse.list_commits(_sqlrepo(result), ref, limit=limit + 1,
                                        offset=offset, path=path))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)
    has_more = len(rows) > limit
    rows = rows[:limit]
    return Response({"commits": rows, "count": len(rows), "has_more": has_more,
                     "offset": offset, "per_page": limit})


@api_view(["GET"])
def commit_detail(request, owner: str, name: str, sha: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    sqlrepo = _sqlrepo(result)
    try:
        full_sha = browse.resolve_ref(sqlrepo, sha)
        commit = browse.get_commit(sqlrepo, full_sha)

        def _detail() -> dict:
            if commit.parents:
                diff = browse.diff_between(sqlrepo, commit.parents[0].decode(), full_sha)
            else:
                diff = _root_diff(result, commit, full_sha)
            return {**browse.commit_to_dict(commit), "diff": diff}

        data = gitcache.cached_read(result, "commit", _ck(full_sha), _detail)
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=404)
    return Response(data)


def _root_diff(result, commit, full_sha: str) -> dict:
    """فرق التزام الجذر (مقارنة بالشجرة الفارغة)."""
    from dulwich.diff_tree import tree_changes

    sqlrepo = _sqlrepo(result)
    files = []
    for change in tree_changes(sqlrepo.object_store, None, commit.tree,
                               want_unchanged=False):
        if change.new is None:
            continue
        path_b = change.new.path or b""
        entry = {"path": path_b.decode("utf-8", "replace"), "old_path": None,
                 "status": "added", "old_sha": None,
                 "new_sha": change.new.sha.decode()}
        blob = browse._blob_text(sqlrepo, entry["new_sha"])
        if blob is not None:
            patch = browse._unified_patch(None, blob, "", entry["path"])
            add, d = browse._patch_stats(patch)
            entry.update({"patch": patch, "additions": add, "deletions": d})
        files.append(entry)
    return {"base": "", "head": full_sha, "files": files,
            "total_additions": sum(f.get("additions", 0) for f in files),
            "total_deletions": sum(f.get("deletions", 0) for f in files)}


@api_view(["GET"])
def tree_view(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    ref = request.query_params.get("ref") or result.default_branch
    path = request.query_params.get("path", "")
    try:
        items = gitcache.cached_read(
            result, "tree", _ck(ref, path),
            lambda: browse.browse_tree(_sqlrepo(result), ref, path))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=404)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response({"ref": ref, "path": path, "items": items})


@api_view(["GET"])
def content_view(request, owner: str, name: str):
    """محتوى ملف: نص JSON أو raw عبر ?raw=1."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    ref = request.query_params.get("ref") or result.default_branch
    path = request.query_params.get("path", "")
    if not path:
        return Response({"detail": "المعامل path مطلوب."}, status=400)
    try:
        blob = browse.read_blob(_sqlrepo(result), ref, path)
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=404)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    content = blob["content"]
    max_size = settings.GITFORGE["MAX_RAW_SIZE"]
    if request.query_params.get("raw"):
        return HttpResponse(content[:max_size], content_type="application/octet-stream")
    import base64 as b64

    try:
        text = content.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        text, encoding = None, "binary"
    return Response({
        "path": path, "sha": blob["sha"], "size": blob["size"], "mode": blob["mode"],
        "encoding": encoding, "content": text,
        "content_base64": b64.b64encode(content[:max_size]).decode() if text is None else None,
        "truncated": blob["size"] > max_size,
    })


@api_view(["GET"])
def compare_view(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    # أسماء مقبولة: base/head (القياسية) أو source/target (أدبية)
    base = request.query_params.get("base") or request.query_params.get("target")
    head = request.query_params.get("head") or request.query_params.get("source")
    if not base or not head:
        return Response({"detail": "المعاملان base و head مطلوبان."}, status=400)
    with_patch = request.query_params.get("patch", "1") != "0"
    try:
        data = gitcache.cached_read(
            result, "compare", _ck(base, head, with_patch),
            lambda: browse.compare(_sqlrepo(result), base, head, with_patch=with_patch))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(data)


@api_view(["GET"])
def repo_contributors(request, owner: str, name: str):
    """إحصاءات المساهمين والنشاط الأسبوعي (تحليل حقيقي لشيفات Git) — مُخزّنة مؤقتاً."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    data = gitcache.cached_read(result, "stats", "all",
                                lambda: stats.contributors_stats(_sqlrepo(result)),
                                ttl=gitcache.HEAVY_TTL)
    return Response(data)


@api_view(["GET"])
def repo_code_search(request, owner: str, name: str):
    """بحث داخل المستودع: مسارات ومحتوى ملفات."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    q = request.query_params.get("q", "").strip()
    if not q:
        return Response({"detail": "المعامل q مطلوب."}, status=400)
    ref = request.query_params.get("ref") or result.default_branch
    try:
        return Response(gitcache.cached_read(
            result, "codesearch", _ck(ref, q),
            lambda: search_repo(_sqlrepo(result), ref, q),
            ttl=gitcache.HEAVY_TTL))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
def repo_blame(request, owner: str, name: str):
    """إسناد أسطر الملف إلى آخر التزام غيّرها (git blame حقيقي عبر Dulwich)."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    ref = request.query_params.get("ref") or result.default_branch
    path = request.query_params.get("path", "").strip()
    if not path:
        return Response({"detail": "المعامل path مطلوب."}, status=400)
    try:
        return Response(gitcache.cached_read(
            result, "blame", _ck(ref, path),
            lambda: blame_mod.blame_file(_sqlrepo(result), ref, path)))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=404)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
def repo_forks(request, owner: str, name: str):
    """قائمة تفريخات المستودع الظاهرة لطالب العرض."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    forks = [f for f in result.forks.filter(is_active=True) if f.can_read(request.user)]
    return Response({"forks": [{
        "full_name": f.slug,
        "owner": f.owner_name,
        "description": f.description,
        "visibility": f.visibility,
        "stars_count": f.stars_count,
        "forks_count": f.forks_count,
        "created_at": f.created_at,
    } for f in forks], "count": len(forks), "total": result.forks_count})


@api_view(["GET"])
def languages_stats(request, owner: str, name: str):
    """إحصاء لغات تقريبي حسب امتدادات ملفات الشجرة (الفرع الافتراضي)."""
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    sqlrepo = _sqlrepo(result)
    try:
        return Response(gitcache.cached_read(
            result, "languages", _ck(result.default_branch),
            lambda: _languages_walk(sqlrepo, result),
            ttl=gitcache.HEAVY_TTL))
    except Exception:
        return Response({"languages": {}})


def _languages_walk(sqlrepo, result):
    ext_map = {
        ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".go": "Go",
        ".rs": "Rust", ".java": "Java", ".c": "C", ".cpp": "C++", ".cs": "C#",
        ".rb": "Ruby", ".php": "PHP", ".html": "HTML", ".css": "CSS",
        ".md": "Markdown", ".sh": "Shell", ".sql": "SQL", ".yaml": "YAML",
        ".yml": "YAML", ".json": "JSON", ".toml": "TOML",
    }
    sizes: dict[str, int] = {}
    items = browse.browse_tree(sqlrepo, result.default_branch, "")

    def collect(entries, prefix=""):
        for e in entries:
            if e["type"] == "tree":
                collect(browse.browse_tree(sqlrepo, result.default_branch, e["path"]))
            else:
                ext = ("." + e["name"].rsplit(".", 1)[-1].lower()) if "." in e["name"] else ""
                lang = ext_map.get(ext)
                if lang and e.get("size"):
                    sizes[lang] = sizes.get(lang, 0) + e["size"]
    collect(items)
    total = sum(sizes.values()) or 1
    return {"languages": {k: round(v / total * 100, 1) for k, v in
                          sorted(sizes.items(), key=lambda x: -x[1])}}


# ---------------------------------------------------------------------------
# الإصدارات
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
def releases_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    if request.method == "GET":
        serializer = ReleaseSerializer(result.releases.all(), many=True)
        return Response({"releases": serializer.data})
    if not result.can_write(request.user):
        return Response({"detail": "مطلوب صلاحية كتابة."}, status=403)
    serializer = ReleaseSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    tag_name = serializer.validated_data["tag_name"]
    ref = result.refs.filter(name=f"refs/tags/{tag_name}").first()
    if ref is None:
        # أنشئ الوسم عند الفرع الافتراضي تلقائياً
        GitRef.objects.create(repo=result, name=f"refs/tags/{tag_name}",
                              sha=result.refs.filter(
                                  name=f"refs/heads/{result.default_branch}").first().sha)
        commit_sha = ""
    else:
        commit_sha = ref.peeled or ref.sha
    release = Release.objects.create(
        repo=result, tag_name=tag_name, name=serializer.validated_data.get("name", ""),
        body=serializer.validated_data.get("body", ""),
        draft=serializer.validated_data.get("draft", False),
        prerelease=serializer.validated_data.get("prerelease", False),
        author=request.user, commit_sha=commit_sha,
    )
    ActivityEvent.objects.create(actor=request.user, event="release", repository=result,
                                 payload={"tag": tag_name})
    audit("release.create", request.user, obj=release)
    return Response(ReleaseSerializer(release).data, status=201)


# ---------------------------------------------------------------------------
# البحث الشامل (فهرس نصي خفيف في قاعدة التحكم)
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([AllowAny])
def global_search(request):
    q = request.query_params.get("q", "").strip()
    if not q:
        # بحث فارغ = إحصاءات عامة (تستخدمها صفحة الهبوط)
        from django.contrib.auth import get_user_model

        return Response({
            "query": "",
            "repositories": [],
            "users": [],
            "issues": [],
            "docs": [],
            "stats": {
                "public_repos": Repository.objects.filter(is_active=True, visibility="public").count(),
                "users": get_user_model().objects.filter(is_active=True).count(),
            },
        })
    user = request.user
    from apps.core import search_index

    docs = search_index.search_docs(q, user, limit=40)
    # مستودعات من وثائق (repo/readme) — مرتبة حسب قوة التطابق
    repos_by_id: dict[int, Repository] = {}
    for d in docs:
        if d["doc_type"] in ("repo", "readme") and d.get("repo"):
            obj = _repo_from_slug(d["repo"])
            if obj is not None and obj.can_read(user):
                repos_by_id.setdefault(obj.pk, obj)
    repos_readable = list(repos_by_id.values())[:20]
    issues = [{
        "repo": d["repo"], "number": _extract_number(d["title"]),
        "title": _strip_number(d["title"]),
        "url": f"/api/v1/repos/{d['repo']}/issues/{_extract_number(d['title'])}/",
        "snippet": d.get("snippet", ""),
    } for d in docs if d["doc_type"] == "issue" and d.get("repo")][:20]
    users = []
    from django.contrib.auth import get_user_model

    users = get_user_model().objects.filter(
        Q(username__icontains=q) | Q(display_name__icontains=q))[:10]
    return Response({
        "query": q,
        "repositories": RepoSerializer(repos_readable, many=True,
                                       context={"request": request}).data,
        "users": [{"username": u.username, "display_name": u.display_name}
                  for u in users],
        "issues": issues,
        "docs": docs,
    })


def _extract_number(title: str) -> int | None:
    try:
        return int(str(title).split("#", 1)[1].split(" ", 1)[0])
    except (IndexError, ValueError):
        return None


def _strip_number(title: str) -> str:
    parts = str(title).split(" ", 1)
    return parts[1] if len(parts) > 1 else title


def _repo_from_slug(slug: str) -> Repository | None:
    """حل 'owner/name' إلى مستودع (slug خاصية محسوبة وليست حقلاً)."""
    owner, _, name = str(slug).partition("/")
    if not owner or not name:
        return None
    return Repository.objects.filter(
        (Q(owner_org__name=owner) | Q(owner_user__username=owner)) & Q(name=name),
        is_active=True,
    ).select_related("owner_user", "owner_org", "storage_backend").first()


# ---------------------------------------------------------------------------
# تنزيل أرشيف الشجرة (zip / tar.gz) — مولّد فعلي من كائنات Git
# ---------------------------------------------------------------------------
@api_view(["GET"])
def repo_archive(request, owner: str, name: str):
    import io
    import tarfile
    import zipfile

    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    repo = result
    fmt = (request.query_params.get("format") or "zip").lower()
    ref = request.query_params.get("ref") or repo.default_branch
    sqlrepo = _sqlrepo(repo)
    from apps.gitengine.models import GitRef

    try:
        commit = browse.get_commit(sqlrepo, browse.resolve_ref(sqlrepo, ref))
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)

    max_total = 300 * 1024 * 1024  # سقف أمان للحجم الخام
    total = 0
    base_name = f"{repo.owner_name}-{repo.name}-{str(ref)[:20].replace('/', '-')}"
    if fmt in ("zip", ""):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for path, data in _walk_tree_blobs(sqlrepo, commit.tree):
                total += len(data)
                if total > max_total:
                    return Response({"detail": "المستودع أكبر من حد التنزيل."},
                                    status=400)
                zf.writestr(f"{base_name}/{path}", data)
        payload = buf.getvalue()
        resp = HttpResponse(payload, content_type="application/zip")
        resp["Content-Disposition"] = f'attachment; filename="{base_name}.zip"'
        audit("repo.archive", request.user, obj=repo, ref=str(ref), format="zip")
        return resp
    if fmt in ("tar", "tar.gz", "tgz"):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for path, data in _walk_tree_blobs(sqlrepo, commit.tree):
                total += len(data)
                if total > max_total:
                    return Response({"detail": "المستودع أكبر من حد التنزيل."},
                                    status=400)
                import tarfile as _t

                info = _t.TarInfo(f"{base_name}/{path}")
                info.size = len(data)
                info.mtime = int(commit.commit_time)
                tf.addfile(info, io.BytesIO(data))
        payload = buf.getvalue()
        resp = HttpResponse(payload, content_type="application/gzip")
        resp["Content-Disposition"] = f'attachment; filename="{base_name}.tar.gz"'
        audit("repo.archive", request.user, obj=repo, ref=str(ref), format="tar.gz")
        return resp
    return Response({"detail": "الصيغة مدعومة: zip أو tar.gz فقط."}, status=400)


def _walk_tree_blobs(sqlrepo, tree_sha_bytes, prefix: str = ""):
    """مسح شجري كامل يعيد (مسار، محتوى) لكل ملف داخل الشجرة."""
    from dulwich.objects import Blob, Tree

    tree = sqlrepo.object_store[tree_sha_bytes]
    if not isinstance(tree, Tree):
        return
    for entry in sorted(tree.items(), key=lambda e: e.path):
        name = entry.path.decode("utf-8", "replace")
        path = f"{prefix}/{name}" if prefix else name
        node = sqlrepo.object_store[entry.sha]
        if isinstance(node, Tree):
            yield from _walk_tree_blobs(sqlrepo, entry.sha, path)
        elif isinstance(node, Blob) and entry.mode not in (0o120000, 0o160000):
            yield path, node.data
