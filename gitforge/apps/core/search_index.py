"""خدمة فهرسة البحث النصي الخفيف.

تفهرس: المستودعات (الاسم + الوصف + الموضوعات + README) والمشاكل وطلبات الدمج.
تُستدعى تلقائياً من مستقبلات الإشارات في apps.core.receivers_search،
ويمكن استدعاؤها يدوياً بعد الدفع لإعادة فهرسة README.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("gitforge.search")

MAX_TEXT = 20_000  # حد نص README المفهرس لكل وثيقة


def _repo_readme_text(repo) -> str:
    """قراءة README الفرع الافتراضي (إن وجد) من محرك Git عبر التجمع."""
    from apps.gitengine import browse
    from apps.gitengine.repo import SqlRepo

    try:
        items = browse.browse_tree(SqlRepo(repo), repo.default_branch, "")
    except Exception:
        return ""
    entry = next((i for i in items if i["type"] != "tree" and i["name"].lower().startswith("readme")), None)
    if entry is None:
        return ""
    try:
        blob = browse.read_blob(SqlRepo(repo), repo.default_branch, entry["path"])
        return blob["content"].decode("utf-8", "replace")[:MAX_TEXT]
    except Exception:
        return ""


def _visibility_is_public(repo) -> bool:
    return (repo.visibility or "public") == "public"


def index_repo(repo) -> None:
    """فهرس وثيقة المستودع + وثيقة README الخاصة به."""
    from apps.core.models import SearchDoc

    text_parts = [repo.description or ""]
    text_parts.extend(repo.topics or [])
    SearchDoc.objects.update_or_create(
        key=f"repo:{repo.pk}",
        defaults={
            "doc_type": "repo", "title": repo.slug,
            "text": "\n".join(p for p in text_parts if p)[:MAX_TEXT],
            "repo": repo, "owner": repo.owner_name,
            "url_hint": f"repo.html?repo={repo.slug}",
            "is_public": _visibility_is_public(repo),
        },
    )
    readme = _repo_readme_text(repo)
    if readme:
        SearchDoc.objects.update_or_create(
            key=f"readme:{repo.pk}",
            defaults={
                "doc_type": "readme", "title": f"README — {repo.slug}",
                "text": readme, "repo": repo, "owner": repo.owner_name,
                "url_hint": f"repo.html?repo={repo.slug}",
                "is_public": _visibility_is_public(repo),
            },
        )
    else:
        SearchDoc.objects.filter(key=f"readme:{repo.pk}").delete()


def index_issue(issue) -> None:
    from apps.core.models import SearchDoc

    SearchDoc.objects.update_or_create(
        key=f"issue:{issue.repo_id}:{issue.number}",
        defaults={
            "doc_type": "issue", "title": f"#{issue.number} {issue.title}",
            "text": (issue.body or "")[:MAX_TEXT], "repo": issue.repo,
            "owner": issue.repo.owner_name,
            "url_hint": f"issues.html?repo={issue.repo.slug}&n={issue.number}",
            "is_public": _visibility_is_public(issue.repo),
        },
    )


def index_pr(pr) -> None:
    from apps.core.models import SearchDoc

    SearchDoc.objects.update_or_create(
        key=f"pr:{pr.repo_id}:{pr.number}",
        defaults={
            "doc_type": "pr", "title": f"#{pr.number} {pr.title}",
            "text": (pr.body or "")[:MAX_TEXT], "repo": pr.repo,
            "owner": pr.repo.owner_name,
            "url_hint": f"pulls.html?repo={pr.repo.slug}&n={pr.number}",
            "is_public": _visibility_is_public(pr.repo),
        },
    )


def deindex_repo(repo) -> None:
    from apps.core.models import SearchDoc

    SearchDoc.objects.filter(repo=repo).delete()


def search_docs(query: str, user, limit: int = 40) -> list[dict]:
    """بحث بمصطلحات مترابطة (AND) داخل الفهرس مع احترام الصلاحيات والترتيب.

    الترتيب: تطابق العنوان أولاً ثم تطابق النص؛ النتائج الخاصة تظهر
    فقط لمن يملك قراءة المستودع المرتبط.
    """
    from django.db.models import Q

    from apps.core.models import SearchDoc

    terms = [t for t in (query or "").split() if len(t) >= 2][:6]
    if not terms:
        return []
    qs = SearchDoc.objects.all()
    for t in terms:
        qs = qs.filter(Q(title__icontains=t) | Q(text__icontains=t))
    qs = qs.select_related("repo")[:limit * 3]
    out, ranked = [], []
    for doc in qs:
        repo = doc.repo
        if repo is None or not repo.is_active:
            continue
        if not doc.is_public and not repo.can_read(user):
            continue
        hit_title = sum(1 for t in terms if t.lower() in doc.title.lower())
        hit_text = sum(1 for t in terms if t.lower() in doc.text.lower())
        snippet = ""
        low = doc.text.lower()
        for t in terms:
            pos = low.find(t.lower())
            if pos >= 0:
                start = max(0, pos - 60)
                snippet = doc.text[start:pos + 120].replace("\n", " ").strip()
                break
        ranked.append((-hit_title, -hit_text, doc.pk, {
            "doc_type": doc.doc_type, "title": doc.title, "snippet": snippet,
            "owner": doc.owner, "url_hint": doc.url_hint,
            "repo": repo.slug if repo else "", "updated_at": doc.updated_at,
        }))
        if len(ranked) >= limit:
            break
    ranked.sort(key=lambda x: (x[0], x[1], x[2]))
    return [item[3] for item in ranked]
