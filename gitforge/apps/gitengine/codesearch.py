"""بحث داخل المستودع: أسماء المسارات ومحتوى النصوص.

الحدود: أقصى عدد ملفات تُفحص، أقصى حجم blob نصي، أقصى نتائج — حماية أداء.
"""
from __future__ import annotations

from apps.gitengine.browse import browse_tree, get_commit, resolve_ref
from apps.gitengine.stats import MAX_TREE_WALK_FILES

MAX_BLOB_BYTES = 512 * 1024     # لا نفحص ملفات أكبر من 512KB نصياً
MAX_PATH_MATCHES = 40
MAX_CODE_MATCHES = 60
MAX_CODE_FILES = 120            # أقصى ملفات محتوى تُفحص نصياً


def _walk_tree(repo, ref: str) -> tuple[list[str], bool]:
    """كل مسارات الملفات في المرجع + هل اقتُطع العرض."""
    out: list[str] = []
    stack = [""]
    truncated = False
    while stack:
        prefix = stack.pop()
        try:
            items = browse_tree(repo, ref, prefix)
        except (KeyError, ValueError):
            continue
        for e in items:
            if e["type"] == "tree":
                stack.append(e["path"])
            else:
                out.append(e["path"])
                if len(out) >= MAX_TREE_WALK_FILES:
                    return out, True
    return out, truncated


def _iter_text_blobs(repo, paths: list[str], ref: str):
    """أعِد (مسار، نص) للملفات النصية القابلة للفحص."""
    from apps.gitengine.browse import read_blob

    count = 0
    for p in paths:
        if count >= MAX_CODE_FILES:
            return
        ext = p.rsplit(".", 1)[-1].lower() if "." in p else ""
        if ext in ("png", "jpg", "jpeg", "gif", "webp", "ico", "pdf", "zip",
                   "gz", "tar", "7z", "exe", "dll", "so", "dylib", "bin", "woff",
                   "woff2", "ttf", "eot", "mp3", "mp4", "avi", "mov", "class",
                   "jar", "pyc", "o", "a", "sqlite", "db"):
            continue
        try:
            blob = read_blob(repo, ref, p)
        except (KeyError, ValueError):
            continue
        if blob["size"] > MAX_BLOB_BYTES or blob["size"] == 0:
            continue
        data = blob["content"]
        if b"\x00" in data[:1024]:  # ثنائي
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        count += 1
        yield p, text


def search_repo(repo, ref: str, query: str) -> dict:
    """بحث عن استعلام نصي في المسارات والمحتوى."""
    sha = resolve_ref(repo, ref)
    get_commit(repo, sha)  # التحقق من صحة المرجع
    q = query.strip()
    q_lower = q.lower()
    if not q_lower:
        return {"query": q, "ref": ref, "path_matches": [], "code_matches": [],
                "file_count": 0, "truncated": False}

    paths, truncated = _walk_tree(repo, ref)
    path_matches = [p for p in paths if q_lower in p.lower()][:MAX_PATH_MATCHES]
    code_matches: list[dict] = []
    for p, text in _iter_text_blobs(repo, paths, ref):
        if p in path_matches:
            continue  # لا نكرّر الملفات الواضحة من المسار في نتائج الكود
        if q_lower not in text.lower():
            continue
        lines = text.splitlines()
        shown = 0
        for i, line in enumerate(lines, 1):
            if q_lower in line.lower():
                code_matches.append({
                    "path": p, "line": i,
                    "text": line.strip()[:240],
                })
                shown += 1
                if len(code_matches) >= MAX_CODE_MATCHES:
                    return {
                        "query": q, "ref": ref, "path_matches": path_matches,
                        "code_matches": code_matches, "file_count": len(paths),
                        "truncated": True,
                    }
                if shown >= 5:
                    break
    return {
        "query": q, "ref": ref, "path_matches": path_matches,
        "code_matches": code_matches, "file_count": len(paths),
        "truncated": truncated,
    }
