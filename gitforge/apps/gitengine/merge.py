"""الدمج: أساس مشترك، fast-forward، ودمج ثلاثي الاتجاهات عبر Dulwich."""
from __future__ import annotations

import time

from dulwich.graph import can_fast_forward, find_merge_base
from dulwich.merge import three_way_merge
from dulwich.objects import Commit, ObjectID, Tag

from apps.gitengine.repo import SqlRepo


class MergeConflictError(Exception):
    """تعارضات دمج غير قابلة للحل تلقائياً."""


class MergeError(Exception):
    pass


def make_author(username: str, email: str) -> bytes:
    """صيغة ident فقط: name <email> — الوقت يُحفظ في حقوله المنفصلة."""
    return f"{username} <{email}>".encode()


def merge_request_commits(repo: SqlRepo, source_sha: str, target_sha: str) -> list[str]:
    """commits الموجودة في المصدر وليست في الهدف."""
    from apps.gitengine.browse import _all_ancestors

    return list(_all_ancestors(repo, source_sha) - _all_ancestors(repo, target_sha))


def perform_merge(
    repo: SqlRepo,
    target_ref: str,
    source_sha: str,
    committer_name: str,
    committer_email: str,
    message: str | None = None,
    method: str = "merge",
) -> dict:
    """دمج source_sha في target_ref داخل المستودع (لا يلمس المرجع عند تعارض).

    method: fast_forward (إن أمكن وإلا فشل) | merge (ثلاثي الاتجاهات)
    يعيد {'merge_sha', 'fast_forward', 'conflicts': []}
    """
    from apps.gitengine.models import GitRef

    target_entry = GitRef.objects.filter(repo=repo.dj_repo, name=target_ref).first()
    if target_entry is None:
        raise MergeError(f"الفرع الهدف غير موجود: {target_ref}")
    target_sha = target_entry.peeled or target_entry.sha

    source_commit = _get_commit(repo, source_sha)
    target_commit = _get_commit(repo, target_sha)

    # مرر شيفات hex كـ bytes متسقة مع معرفات commit الداخلية (bytes)
    ff = can_fast_forward(repo, ObjectID(target_sha.encode()),
                          ObjectID(source_sha.encode()))

    if method == "fast_forward":
        if not ff:
            raise MergeConflictError("لا يمكن الدمج السريع: الهدف تحرك بعد تفريع المصدر.")
        GitRef.objects.filter(repo=repo.dj_repo, name=target_ref).update(sha=source_sha, peeled="")
        return {"merge_sha": source_sha, "fast_forward": True, "conflicts": []}

    if ff:
        # دمج سريع حتى مع method=merge — أرخص وأنظف
        GitRef.objects.filter(repo=repo.dj_repo, name=target_ref).update(sha=source_sha, peeled="")
        return {"merge_sha": source_sha, "fast_forward": True, "conflicts": []}

    # دمج ثلاثي الاتجاهات
    bases = find_merge_base(repo, [ObjectID(target_sha.encode()),
                                   ObjectID(source_sha.encode())])
    base_commit = _get_commit(repo, bases[0].decode()) if bases else None
    merged_tree, conflicts = three_way_merge(
        repo.object_store, base_commit, target_commit, source_commit
    )
    if conflicts:
        raise MergeConflictError(
            "تعارضات دمج في المسارات: " + ", ".join(c.decode("utf-8", "replace") for c in conflicts)
        )

    # أضف الشجرة المدموجة إلى المخزن وابنِ commit دمج
    repo.object_store.add_object(merged_tree)
    msg = message or (
        f"Merge commit '{source_sha[:10]}' into {target_ref.removeprefix('refs/heads/')}"
    ).encode()
    merge_commit = Commit()
    merge_commit.tree = merged_tree.id
    merge_commit.parents = [target_sha.encode(), source_sha.encode()]
    merge_commit.committer = make_author(committer_name, committer_email)
    merge_commit.author = make_author(committer_name, committer_email)
    merge_commit.commit_time = merge_commit.author_time = int(time.time())
    merge_commit.commit_timezone = merge_commit.author_timezone = 0
    merge_commit.encoding = b"UTF-8"
    merge_commit.message = msg.encode() if isinstance(msg, str) else msg
    repo.object_store.add_object(merge_commit)

    GitRef.objects.filter(repo=repo.dj_repo, name=target_ref).update(
        sha=merge_commit.id.decode(), peeled=""
    )
    return {
        "merge_sha": merge_commit.id.decode(),
        "fast_forward": False,
        "conflicts": [],
    }


def _get_commit(repo: SqlRepo, sha: str) -> Commit:
    type_num, raw = repo.object_store.get_raw(sha.encode())
    if type_num not in (Commit.type_num, Tag.type_num):
        raise MergeError(f"{sha} ليس commit")
    obj = repo.object_store[sha.encode()]
    if isinstance(obj, Tag):
        obj = repo.object_store[obj.object[1]]
    return obj
