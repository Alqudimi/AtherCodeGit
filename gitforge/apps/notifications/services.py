"""خدمات الإشعارات: بناء المستلمين، استخراج المنشَر إليهم (@user)، إنشاء جماعي."""
from __future__ import annotations

import re

from apps.notifications.models import Notification
from apps.repos.models import Collaborator, Repository, Watch

MENTION_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9][A-Za-z0-9_.-]{0,38}[A-Za-z0-9])")

URL_FOR = {
    "issue": lambda repo, n, _: f"issues.html?repo={repo}&n={n}",
    "pull_request": lambda repo, n, _: f"pulls.html?repo={repo}&n={n}",
    "repo": lambda repo, n, kind: (
        f"repo-settings.html?repo={repo}" if kind in ("collaborator_added",) else f"repo.html?repo={repo}"
    ),
    "org": lambda repo, _n, _k: f"orgs.html",
}


def mention_usernames(text: str) -> list[str]:
    """استخرج أسماء المستخدمين المُشار إليهم بصيغة @name من نص."""
    if not text:
        return []
    seen: list[str] = []
    for m in MENTION_RE.finditer(text):
        name = m.group(1)
        if name.lower() not in [s.lower() for s in seen]:
            seen.append(name)
    return seen


def repo_audience(repo: Repository) -> list[int]:
    """جمهور افتراضي لإشعارات المستودع: المتابعون + المالك (مستخدم) + المتعاونون."""
    ids = set(Watch.objects.filter(repo=repo).values_list("user_id", flat=True))
    if repo.owner_user_id:
        ids.add(repo.owner_user_id)
    ids.update(Collaborator.objects.filter(repo=repo).values_list("user_id", flat=True))
    return list(ids)


def notify(recipients, *, actor, verb: str, repo: Repository | None = None,
           subject_type: str = "repo", subject_number: int | None = None,
           title: str = "", snippet: str = "", url: str = "") -> int:
    """أنشئ إشعارات لقائمة مستلمين (مستخدمون أو أرقام مفاتيح) مع استبعاد الفاعل."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    ids: set[int] = set()
    for r in recipients or []:
        if r is None:
            continue
        ids.add(r.pk if hasattr(r, "pk") else int(r))
    if actor is not None:
        ids.discard(actor.pk)
    if not ids:
        return 0
    existing = User.objects.filter(pk__in=ids, is_active=True)
    link = url or URL_FOR.get(subject_type, lambda *_a: "")(
        repo.slug if repo else "", subject_number, verb)
    snippet = (snippet or "")[:300]
    objects = [
        Notification(
            recipient_id=uid, actor=actor, verb=verb, repo=repo,
            subject_type=subject_type, subject_number=subject_number,
            title=title[:300], snippet=snippet, url=link,
        )
        for uid in existing.values_list("pk", flat=True)
    ]
    created = Notification.objects.bulk_create(objects, batch_size=200)
    return len(created)


def notify_mentions(text: str, *, actor, verb: str = "mentioned",
                    exclude=(), **kwargs) -> int:
    """أشعر المستخدمين المُشار إليهم في نص (مع استبعاد قائمة أسماء)."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    names = mention_usernames(text)
    if not names:
        return 0
    skip = {e.lower() if isinstance(e, str) else "" for e in exclude}
    skip.add(actor.username.lower() if actor else "")
    names = [n for n in names if n.lower() not in skip]
    if not names:
        return 0
    users = User.objects.filter(username__in=names, is_active=True)
    return notify(users, actor=actor, verb=verb, **kwargs)


def split_recipients(repo: Repository | None = None, *, mentioned: list[int] | None = None,
                     extra=(), audience: bool = False) -> tuple[dict[str, list[int]], list[int]]:
    """مساعد لفصل مجموعات المستلمين حسب الفعل — يُستخدم عند الحاجة."""
    groups: dict[str, list[int]] = {}
    if mentioned:
        groups["mentioned"] = list(mentioned)
    groups["other"] = [int(e) for e in extra if e]
    if audience and repo is not None:
        groups["other"].extend(repo_audience(repo))
    return groups, list({i for lst in groups.values() for i in lst})
