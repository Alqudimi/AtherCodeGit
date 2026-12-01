"""استعراض محتوى المستودعات: commits / trees / blobs / diffs.

كل القراءات تمر عبر SqlRepo (فوق تجمع التخزين SQL).
"""
from __future__ import annotations

import difflib

from dulwich.diff_tree import tree_changes
from dulwich.objects import Blob, Commit, Tree
from dulwich.objects import hex_to_sha  # noqa: F401

from apps.gitengine.repo import SqlRepo

MODE_FMT = {
    0o100644: "blob",
    0o100755: "blob-executable",
    0o120000: "symlink",
    0o160000: "submodule",
    0o040000: "tree",
}


def resolve_ref(repo: SqlRepo, ref_or_sha: str) -> str:
    """حل اسم فرع/وسم/شيف إلى شيف commit."""
    from apps.gitengine.models import GitRef

    candidates = [
        ref_or_sha,
        f"refs/heads/{ref_or_sha}",
        f"refs/tags/{ref_or_sha}",
    ]
    for c in candidates:
        row = GitRef.objects.filter(repo=repo.dj_repo, name=c).first()
        if row is not None:
            return row.peeled or row.sha
    # شيف مباشر
    if ref_or_sha and len(ref_or_sha) >= 7 and all(ch in "0123456789abcdef" for ch in ref_or_sha.lower()):
        full = _expand_sha(repo, ref_or_sha.lower())
        if full:
            return full
    raise KeyError(f"مرجع غير معروف: {ref_or_sha}")


def _expand_sha(repo: SqlRepo, prefix: str) -> str | None:
    from apps.storage.models import GitObjectIndex

    e = GitObjectIndex.objects.filter(repo=repo.dj_repo, sha=prefix).first()
    if e:
        return e.sha
    e = GitObjectIndex.objects.filter(repo=repo.dj_repo, sha__startswith=prefix).first()
    return e.sha if e else None


def get_commit(repo: SqlRepo, sha: str) -> Commit:
    type_num, raw = repo.object_store.get_raw(sha.encode())
    if type_num != Commit.type_num:
        raise KeyError(f"{sha} ليس commit")
    return Commit.from_raw_string(type_num, raw)


def commit_to_dict(commit: Commit) -> dict:
    return {
        "sha": commit.id.decode(),
        "message": commit.message.decode("utf-8", "replace"),
        "author": _parse_ident(commit.author),
        "committer": _parse_ident(commit.committer),
        "authored_at": commit.author_time,
        "committed_at": commit.commit_time,
        "parents": [p.decode() for p in commit.parents],
    }


def _parse_ident(ident: bytes) -> dict:
    text = ident.decode("utf-8", "replace")
    name, _, email = text.rpartition("<")
    return {"name": name.strip() or text, "email": email.rstrip(">").strip()}


def list_commits(repo: SqlRepo, ref: str, limit: int = 50, offset: int = 0,
                 path: str | None = None) -> list[dict]:
    """أحدث commits من مرجع (ترتيب زمني عبر أهلي الأب)."""
    sha = resolve_ref(repo, ref)
    results, seen, queue = [], set(), [(sha, 0)]
    skipped = 0
    while queue:
        head, depth = queue.pop(0)
        if head in seen:
            continue
        seen.add(head)
        commit = get_commit(repo, head)
        if path and not _touches_path(repo, commit, path):
            for p in commit.parents:
                queue.append((p.decode(), depth))
            continue
        if skipped < offset:
            skipped += 1
            queue.extend((p.decode(), depth + 1) for p in commit.parents)
            continue
        results.append(commit_to_dict(commit))
        if len(results) >= limit:
            break
        queue.extend((p.decode(), depth + 1) for p in commit.parents)
    return results


def _touches_path(repo: SqlRepo, commit: Commit, path: str) -> bool:
    """هل يغيّر هذا الالتزام المسار (تقريب: هل يوجد المسار في شجرته)؟"""
    try:
        tree = repo.object_store[commit.tree]
        tree.lookup_path(repo.object_store.__getitem__, path.strip("/").encode())
        return True
    except KeyError:
        return False


def browse_tree(repo: SqlRepo, ref: str, path: str = "") -> list[dict]:
    """قائمة عناصر شجرة (مجلدات وملفات) عند مسار."""
    sha = resolve_ref(repo, ref)
    commit = get_commit(repo, sha)
    tree = repo.object_store[commit.tree]
    if path:
        mode, tree_sha = tree.lookup_path(repo.object_store.__getitem__, path.strip("/").encode())
        node = repo.object_store[tree_sha]
        if not isinstance(node, Tree):
            raise ValueError("المسار ملف وليس مجلداً؛ استخدم نقطة النهاية content.")
    else:
        node = tree
    out = []
    for entry in node.items():
        kind = MODE_FMT.get(entry.mode, "blob")
        size = None
        if kind in ("blob", "blob-executable"):
            try:
                size = len(repo.object_store[entry.sha].data)
            except KeyError:
                size = None
        out.append({
            "name": entry.path.decode("utf-8", "replace"),
            "path": (path.strip("/") + "/" if path else "") + entry.path.decode("utf-8", "replace"),
            "type": kind,
            "mode": oct(entry.mode),
            "sha": entry.sha.decode(),
            "size": size,
        })
    out.sort(key=lambda x: (x["type"] != "tree", x["name"].lower()))
    return out


def read_blob(repo: SqlRepo, ref: str, path: str) -> dict:
    """قراءة ملف: يعيد البيانات الخام (حتى MAX_RAW_SIZE)."""
    sha = resolve_ref(repo, ref)
    commit = get_commit(repo, sha)
    tree = repo.object_store[commit.tree]
    mode, blob_sha = tree.lookup_path(repo.object_store.__getitem__, path.strip("/").encode())
    blob = repo.object_store[blob_sha]
    if not isinstance(blob, Blob):
        raise ValueError("المسار ليس ملفاً")
    return {
        "sha": blob.id.decode(), "mode": oct(mode), "size": len(blob.data),
        "content": blob.data,
    }


# ---------------------------------------------------------------------------
# الفروقات (diffs)
# ---------------------------------------------------------------------------
def _blob_text(repo: SqlRepo, sha_hex: str) -> bytes | None:
    try:
        obj = repo.object_store[sha_hex.encode()]
        return obj.data if isinstance(obj, Blob) else None
    except KeyError:
        return None


def _unified_patch(old_data: bytes | None, new_data: bytes | None,
                   old_path: str, new_path: str) -> str:
    a = (old_data or b"").decode("utf-8", "replace").splitlines(keepends=True)
    b = (new_data or b"").decode("utf-8", "replace").splitlines(keepends=True)
    from_header = f"a/{old_path}" if old_path else "/dev/null"
    to_header = f"b/{new_path}" if new_path else "/dev/null"
    diff = difflib.unified_diff(a, b, fromfile=from_header, tofile=to_header, n=3)
    return "".join(diff)


def _patch_stats(patch: str) -> tuple[int, int]:
    add = d = 0
    for line in patch.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            add += 1
        elif line.startswith("-") and not line.startswith("---"):
            d += 1
    return add, d


def diff_between(repo: SqlRepo, base_sha: str, head_sha: str,
                 with_patch: bool = True) -> dict:
    """الفرق بين شيفين: ملفات متغيرة + إحصاءات + نص patch."""
    from dulwich.diff_tree import CHANGE_ADD, CHANGE_COPY, CHANGE_DELETE, \
        CHANGE_MODIFY, CHANGE_RENAME, CHANGE_UNCHANGED

    base = get_commit(repo, base_sha)
    head = get_commit(repo, head_sha)
    status_map = {
        CHANGE_ADD: "added", CHANGE_DELETE: "removed",
        CHANGE_MODIFY: "modified", CHANGE_COPY: "copied",
        CHANGE_RENAME: "renamed", CHANGE_UNCHANGED: "unchanged",
    }
    files = []
    for change in tree_changes(repo.object_store, base.tree, head.tree,
                               want_unchanged=False):
        old, new = change.old, change.new
        old_path_b = old.path if old is not None else None
        new_path_b = new.path if new is not None else None
        if old_path_b is None and new_path_b is None:
            continue
        path = (new_path_b or old_path_b or b"").decode("utf-8", "replace")
        old_p = (old_path_b or b"").decode("utf-8", "replace")
        new_p = (new_path_b or b"").decode("utf-8", "replace")
        entry = {
            "path": path,
            "old_path": old_p if (old_p and old_p != path) else None,
            "status": status_map.get(change.type, change.type),
            "old_sha": old.sha.decode() if old is not None else None,
            "new_sha": new.sha.decode() if new is not None else None,
        }
        if with_patch:
            old_data = _blob_text(repo, entry["old_sha"]) if entry["old_sha"] else None
            new_data = _blob_text(repo, entry["new_sha"]) if entry["new_sha"] else None
            patch = _unified_patch(old_data, new_data, old_p, new_p)
            add, d = _patch_stats(patch)
            entry["additions"], entry["deletions"] = add, d
            entry["patch"] = patch
        files.append(entry)
    return {
        "base": base.id.decode(), "head": head.id.decode(),
        "files": files,
        "total_additions": sum(f.get("additions", 0) for f in files),
        "total_deletions": sum(f.get("deletions", 0) for f in files),
    }


def patch_anchors(files: list[dict]) -> dict[str, dict[str, set[int]]]:
    """استخراج أسطر المرساة من نصوص patch الموحدة.

    يعيد قاموساً: path → {"old": {أرقام أسطر الطرف القديم}, "new": {...}}
    تُستخدم للتحقق من صحة مراساة تعليقات المراجعة السطرية.
    """
    import re as _re

    anchors: dict[str, dict[str, set[int]]] = {}
    hunk_re = _re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
    for f in files or []:
        patch = f.get("patch") or ""
        path = f.get("path") or ""
        if not patch or not path:
            continue
        old_no = new_no = None
        old_set: set[int] = set()
        new_set: set[int] = set()
        for line in patch.splitlines():
            if line.startswith("@@"):
                m = hunk_re.match(line)
                if not m:
                    continue
                old_no, new_no = int(m.group(1)), int(m.group(2))
                old_set.add(old_no)
                new_set.add(new_no)
                continue
            if old_no is None:
                continue
            if line.startswith("---") or line.startswith("+++"):
                continue
            if line.startswith("-"):
                old_set.add(old_no)
                old_no += 1
            elif line.startswith("+"):
                new_set.add(new_no)
                new_no += 1
            else:
                old_set.add(old_no)
                new_set.add(new_no)
                old_no += 1
                new_no += 1
        anchors[path] = {"old": old_set, "new": new_set}
    return anchors


def compare(repo: SqlRepo, base_ref: str, head_ref: str, with_patch: bool = True) -> dict:
    """مقارنة فرعين: commits المضافة + الفرق الشجري."""
    base_sha = resolve_ref(repo, base_ref)
    head_sha = resolve_ref(repo, head_ref)
    # commits بين القاعدين: أسلاف head غير أسلاف base
    base_ancestors = _all_ancestors(repo, base_sha)
    head_ancestors = _all_ancestors(repo, head_sha)
    new_shas = head_ancestors - base_ancestors
    commits = []
    for s in new_shas:
        try:
            commits.append(commit_to_dict(get_commit(repo, s)))
        except KeyError:
            pass
    commits.sort(key=lambda c: c["committed_at"], reverse=True)
    diff = diff_between(repo, base_sha, head_sha, with_patch=with_patch)
    return {
        "base_ref": base_ref, "head_ref": head_ref,
        "base_sha": base_sha, "head_sha": head_sha,
        "commits": commits[:100],
        "diff": diff,
    }


def _all_ancestors(repo: SqlRepo, sha: str) -> set[str]:
    seen, stack = set(), [sha]
    while stack:
        s = stack.pop()
        if s in seen:
            continue
        seen.add(s)
        try:
            commit = get_commit(repo, s)
        except KeyError:
            continue
        stack.extend(p.decode() for p in commit.parents)
    return seen
