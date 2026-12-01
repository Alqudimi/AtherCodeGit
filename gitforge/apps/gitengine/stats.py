"""إحصاءات Git: المساهمون، النشاط الأسبوعي، وإجماليات الإضافات/الحذف.

القراءة كلها عبر SqlRepo فوق تجمع التخزين؛ التحليل محدود بـ MAX_ANALYZE
الالتزام لكل مستودع لكل استدعاء (حماية أداء)، ويُشار لذلك بعلم truncated.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_tz

from apps.gitengine.browse import _all_ancestors, _blob_text, commit_to_dict, get_commit
from apps.gitengine.models import GitRef

MAX_ANALYZE = 400          # أقصى التزامات تُحسب لها الفروق النصية
MAX_TREE_WALK_FILES = 5000  # حماية من الشجرات الضخمة عند البحث


def _first_parent_diff_stats(repo: SqlRepo, sha: str) -> tuple[int, int]:
    """(إضافات، حذف) لالتزام واحد مقارنة بأول والد له (بالنص فقط)."""
    from apps.gitengine.browse import diff_between

    commit = get_commit(repo, sha)
    if not commit.parents:
        return _root_diff_stats(repo, sha)
    parent = commit.parents[0].decode()
    try:
        d = diff_between(repo, parent, sha, with_patch=True)
    except Exception:
        return 0, 0
    return d["total_additions"], d["total_deletions"]


def _root_diff_stats(repo: SqlRepo, sha: str) -> tuple[int, int]:
    """حساب إضافات التزام الجذر: مقارنة بالشجرة الفارغة عبر متطفل بسيط."""
    from dulwich.diff_tree import tree_changes

    commit = get_commit(repo, sha)
    add = 0
    try:
        for change in tree_changes(repo.object_store, None, commit.tree,
                                   want_unchanged=False):
            new = change.new
            if new is not None and new.sha:
                obj = _blob_text(repo, new.sha.decode())
                if obj is not None:
                    add += len(obj.splitlines())
    except Exception:
        pass
    return add, 0


def collect_commit_set(repo: SqlRepo) -> list[str]:
    """كل شيوفات المستودع (أسلاف كل الفروع) مرة واحدة."""
    seen: set[str] = set()
    for ref in GitRef.objects.filter(repo=repo.dj_repo, name__startswith="refs/heads/"):
        seen |= _all_ancestors(repo, ref.peeled or ref.sha)
    return list(seen)


def contributors_stats(repo: SqlRepo) -> dict:
    """إحصاء المساهمين + النشاط الأسبوعي + الإجماليات."""
    shas = collect_commit_set(repo)
    by_sha: dict[str, dict] = {}
    for s in shas:
        try:
            by_sha[s] = commit_to_dict(get_commit(repo, s))
        except KeyError:
            continue
    ordered = sorted(by_sha.values(), key=lambda c: c["committed_at"])
    analyze = ordered[-MAX_ANALYZE:] if len(ordered) > MAX_ANALYZE else ordered
    truncated = len(ordered) > MAX_ANALYZE

    # إجماليات الفروق للالتزامات المحللة فقط (ممر واحد)
    diff_cache: dict[str, tuple[int, int]] = {}
    for c in analyze:
        diff_cache[c["sha"]] = _first_parent_diff_stats(repo, c["sha"])

    authors: dict[str, dict] = {}
    for c in ordered:
        email = c["author"]["email"] or c["author"]["name"]
        a = authors.setdefault(email, {
            "name": c["author"]["name"], "email": email,
            "commits": 0, "additions": 0, "deletions": 0,
            "first_commit": c["committed_at"], "last_commit": c["committed_at"],
        })
        a["commits"] += 1
        a["last_commit"] = max(a["last_commit"], c["committed_at"])
        a["first_commit"] = min(a["first_commit"], c["committed_at"])
        st = diff_cache.get(c["sha"])
        if st:
            a["additions"] += st[0]
            a["deletions"] += st[1]

    # ربط المساهمين بحسابات المنصة إن أمكن (حسب البريد أو الاسم)
    try:
        from django.contrib.auth import get_user_model

        User = get_user_model()
        emails = list(authors.keys())
        matched = User.objects.filter(email__in=emails)
        email_user = {u.email: u.username for u in matched}
        for email, a in authors.items():
            a["username"] = email_user.get(email, "")
    except Exception:
        pass

    contributors = sorted(authors.values(), key=lambda a: -a["commits"])

    # النشاط الأسبوعي: آخر 52 أسبوعاً (ابتداءً من بداية الأسبوع)
    now = datetime.now(dt_tz.utc)
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0)
    weeks: dict[str, dict] = {}
    for i in range(52):
        start = week_start - timedelta(weeks=i)
        weeks[start.strftime("%Y-%m-%d")] = {
            "week_start": start.strftime("%Y-%m-%d"),
            "commits": 0, "additions": 0, "deletions": 0,
        }
    for c in ordered:
        ts = datetime.fromtimestamp(c["committed_at"], dt_tz.utc)
        ws = (ts - timedelta(days=ts.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0).strftime("%Y-%m-%d")
        if ws in weeks:
            weeks[ws]["commits"] += 1
            st = diff_cache.get(c["sha"])
            if st:
                weeks[ws]["additions"] += st[0]
                weeks[ws]["deletions"] += st[1]
    weekly = [weeks[k] for k in sorted(weeks.keys())]

    return {
        "contributors": contributors,
        "weekly": weekly,
        "total_commits": len(ordered),
        "total_additions": sum(v[0] for v in diff_cache.values()),
        "total_deletions": sum(v[1] for v in diff_cache.values()),
        "analyzed_commits": len(analyze),
        "truncated": truncated,
    }
