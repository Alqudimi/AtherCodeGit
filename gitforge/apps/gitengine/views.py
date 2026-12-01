"""بروتوكول Git الذكي عبر HTTP (info/refs + upload-pack + receive-pack).

جسر بين Django وDulwich: تُصادَق الطلبات (Basic: كلمة مرور أو توكن)، وتُفحص
الصلاحيات (قراءة/كتابة)، ويُحد حجم الدفعات، ثم يُسلَّم العبء لمعالجات Dulwich
على مستودع SQL مباشرة. بعد كل دفع ناجح تُطلق إشارة git_push للويبهوك وCI.
"""
from __future__ import annotations

import logging
from urllib.parse import parse_qs

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from dulwich.errors import GitProtocolError, NotGitRepository
from dulwich.server import ReceivePackHandler, UploadPackHandler
from dulwich.web import get_info_refs, handle_service_request, url_prefix

from apps.accounts.auth import basic_authenticate
from apps.core.exceptions import BackendQuotaExceededError, StoragePoolFullError
from apps.gitengine.backend import GitForgeBackend
from apps.gitengine.signals import git_push
from apps.repos.models import Repository

logger = logging.getLogger("gitforge.gitengine")

SERVICES = {
    b"git-upload-pack": UploadPackHandler,
    b"git-receive-pack": ReceivePackHandler,
}


class _MatchShim:
    """يقلد re.Match بما يتوقعه dulwich.web.

    url_prefix(mat) يحسب ما قبل بداية المطابقة (مسار المستودع)،
    و mat.group() للخدمة نفسها (مثل /git-upload-pack).
    """

    def __init__(self, repo_path: str, service: str):
        self._prefix = "/" + repo_path.strip("/")
        self._tail = "/" + service

    @property
    def string(self) -> str:
        return self._prefix + self._tail

    def start(self, group: int = 0) -> int:
        return len(self._prefix)

    def group(self, i: int = 0):
        return self._tail


class _ReqShim:
    """يقلد HTTPGitRequest من dulwich ويجمع الاستجابة في ذاكرة مؤقتة."""

    def __init__(self, environ: dict, service: str):
        self.environ = environ
        self.dumb = False
        self.handlers = SERVICES
        self.status = "200 OK"
        self.headers: list[tuple[str, str]] = []
        self.buffer = bytearray()

    def nocache(self) -> None:
        self.headers.extend([
            ("Expires", "Fri, 01 Jan 1980 00:00:00 GMT"),
            ("Pragma", "no-cache"),
            ("Cache-Control", "no-cache, max-age=0, must-revalidate"),
        ])

    def respond(self, status: str = "200 OK", content_type: str | None = None,
                headers=None):
        self.status = status
        if headers:
            self.headers.extend(headers)
        if content_type:
            self.headers.append(("Content-Type", content_type))

        def write(data: bytes):
            self.buffer.extend(data)
            return len(data)

        return write

    def not_found(self, message: str) -> bytes:
        self.respond("404 Not Found", "text/plain")
        return message.encode("utf-8", "replace")

    def forbidden(self, message: str) -> bytes:
        self.respond("403 Forbidden", "text/plain")
        return message.encode("utf-8", "replace")


def _plain(status: int, message: str, *, www_auth: bool = False) -> HttpResponse:
    resp = HttpResponse(message, status=status, content_type="text/plain; charset=utf-8")
    if www_auth:
        resp.headers["WWW-Authenticate"] = 'Basic realm="GitForge"'
    return resp


def _resolve_repo(owner: str, repo_name: str):
    return Repository.objects.filter(
        models_query(owner, repo_name)
    ).select_related("owner_user", "owner_org", "storage_backend").first()


def models_query(owner: str, repo_name: str):
    from django.db.models import Q

    return (Q(owner_org__name=owner) | Q(owner_user__username=owner)) & Q(name=repo_name)


def _authenticate(request):
    """يعيد (user, auth_method) أو (None, None) مع تسجيل الدخول الفاشل."""
    result = basic_authenticate(request)
    return result if result else (None, None)


def _collect_push_commits(repo, updates: list[dict]) -> list[dict]:
    """لخص الدفعات: أول رسالة commit لكل مرجع محدث (للنشاط والويبهوك)."""
    from apps.gitengine.repo import SqlRepo

    commits = []
    try:
        sqlrepo = SqlRepo(repo)
        for u in updates[:5]:
            if not u.get("new"):
                continue
            batch = sqlrepo.branch_commits(u["ref"], limit=5)
            for c in batch:
                commits.append({
                    "sha": c.id.decode(),
                    "message": c.message.decode("utf-8", "replace").strip()[:200],
                    "author": c.author.decode("utf-8", "replace") if c.author else "",
                    "ref": u["ref"],
                })
    except Exception as exc:  # pragma: no cover
        logger.warning("تعذر تلخيص دفعات %s: %s", repo.slug, exc)
    return commits


@csrf_exempt
@require_http_methods(["GET"])
def info_refs(request, owner: str, repo_name: str) -> HttpResponse:
    """GET .../info/refs?service=git-upload-pack|git-receive-pack"""
    dj_repo = _resolve_repo(owner, repo_name)
    if dj_repo is None or not dj_repo.is_active:
        return _plain(404, "المستودع غير موجود.")

    service = parse_qs(request.META.get("QUERY_STRING", "")).get("service", [None])[0]
    is_push = service == "git-receive-pack"

    # المصادقة
    user, method = _authenticate(request)
    if (user is None and not dj_repo.can_read(None)) or (is_push and user is None):
        return _plain(401, "مطلوب مصادقة.", www_auth=True)

    # الصلاحيات
    if not dj_repo.can_read(user):
        return _plain(403, "لا تملك صلاحية قراءة هذا المستودع.")
    if is_push and not dj_repo.can_write(user):
        return _plain(403, "لا تملك صلاحية الدفع إلى هذا المستودع.")

    # حماية الجلسة CSRF غير مطلوبة لعميل git — تم تجاوزها أعلاه
    environ = {
        "QUERY_STRING": request.META.get("QUERY_STRING", ""),
        "REMOTE_ADDR": request.META.get("REMOTE_ADDR", ""),
    }
    req = _ReqShim(environ, service or "")
    backend = GitForgeBackend(dj_repo)
    try:
        chunks = get_info_refs(req, backend, _MatchShim(f"{owner}/{repo_name}.git", service or ""))
        for chunk in chunks:
            req.buffer.extend(chunk if isinstance(chunk, bytes) else chunk.encode())
    except NotGitRepository:
        return _plain(404, "المستودع فارغ أو غير موجود.")
    except GitProtocolError as exc:
        return _plain(400, str(exc))
    return _to_response(req)


@csrf_exempt
@require_http_methods(["POST"])
def service_rpc(request, owner: str, repo_name: str, service: str) -> HttpResponse:
    """POST .../git-upload-pack أو .../git-receive-pack"""
    if service not in ("git-upload-pack", "git-receive-pack"):
        return _plain(404, "خدمة غير معروفة.")
    dj_repo = _resolve_repo(owner, repo_name)
    if dj_repo is None or not dj_repo.is_active:
        return _plain(404, "المستودع غير موجود.")

    is_push = service == "git-receive-pack"
    user, method = _authenticate(request)
    if user is None and (is_push or not dj_repo.can_read(None)):
        return _plain(401, "مطلوب مصادقة.", www_auth=True)
    if not dj_repo.can_read(user):
        return _plain(403, "لا تملك صلاحية القراءة.")
    if is_push and not dj_repo.can_write(user):
        return _plain(403, "لا تملك صلاحية الدفع إلى هذا المستودع.")

    # حد حجم الدفعة (حماية من الاستنزاف)
    length = int(request.META.get("CONTENT_LENGTH") or 0)
    if length and length > settings.GITFORGE["MAX_PUSH_SIZE"]:
        return _plain(413, "حجم الدفعة يتجاوز الحد المسموح.")

    # لقطة المراجع قبل الدفع (لمكافأة الأحداث)
    before = dict(dj_repo.refs.values_list("name", "sha")) if is_push else {}

    environ = {
        "QUERY_STRING": "",
        "CONTENT_TYPE": f"application/x-{service}-request",
        "wsgi.input": request,
        "REMOTE_ADDR": request.META.get("REMOTE_ADDR", ""),
    }
    req = _ReqShim(environ, service)
    backend = GitForgeBackend(dj_repo)
    try:
        chunks = handle_service_request(
            req, backend, _MatchShim(f"{owner}/{repo_name}.git", service)
        )
        for chunk in chunks:
            req.buffer.extend(chunk if isinstance(chunk, bytes) else chunk.encode())
    except (BackendQuotaExceededError, StoragePoolFullError) as exc:
        logger.warning("امتلاء تخزين عند دفع %s: %s", dj_repo.slug, exc)
        return _plain(507, f"فشل الدفع: {exc}")
    except (NotGitRepository, GitProtocolError) as exc:
        return _plain(400, f"خطأ بروتوكول Git: {exc}")
    except Exception as exc:  # pragma: no cover
        logger.exception("خطأ غير متوقع أثناء الخدمة %s", service)
        return _plain(500, f"خطأ داخلي: {exc.__class__.__name__}")

    if is_push:
        _fire_push(dj_repo, user, before)

    return _to_response(req)


def _fire_push(dj_repo: Repository, pusher, before: dict) -> None:
    """قارن المراجع قبل/بعد وأطلق إشارة git_push."""
    from apps.gitengine.models import GitRef

    after = dict(GitRef.objects.filter(repo=dj_repo).values_list("name", "sha"))
    updates = []
    for name, sha in after.items():
        old = before.get(name)
        if old != sha:
            updates.append({"ref": name, "old": old or None, "new": sha})
    for name in set(before) - set(after):
        updates.append({"ref": name, "old": before[name], "new": None})
    if not updates:
        logger.info("دفع بدون تغيير مراجع في %s (before=%s)", dj_repo.slug, sorted(before))
        return
    logger.info("دفعة إلى %s: %d مرجع محدث", dj_repo.slug, len(updates))
    commits = _collect_push_commits(dj_repo, updates)
    git_push.send(
        sender=Repository, repo=dj_repo, pusher=pusher, updates=updates, commits=commits,
    )


def _to_response(req: _ReqShim) -> HttpResponse:
    resp = HttpResponse(bytes(req.buffer), status=int(req.status.split()[0]))
    for k, v in req.headers:
        resp.headers[k] = v
    return resp
