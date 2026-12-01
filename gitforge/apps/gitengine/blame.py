"""git blame حقيقي عبر Dulwich فوق مخزن كائنات SQL.

الخوارزمية: سير على سلسلة الأب الأول من رأس المرجع (مكافئ لسلوك
git blame --first-parent)، مع إسناد الأسطر الجديدة في كل التزام لصاحبه
أولاً بأول من الأحدث للأقدم. الأسطر من فرع الدمج الجانبي تُنسب لالتزام
الدمج نفسه (سلوك --first-parent القياسي).

الحدود: ملف نصي ≤ 512KB و≤ 4000 سطر، وسلسلة ≤ 400 التزام.
النتيجة تُخزَّن في الكاش بمفتاح (شيف الالتزام المحلول، المسار) — شيف
ثابت لا يتغير أبداً فلا حاجة لإبطاله.
"""
from __future__ import annotations

import difflib

from dulwich.objects import Blob, Commit

from apps.gitengine.browse import get_commit, resolve_ref

MAX_FILE_BYTES = 512 * 1024
MAX_LINES = 4000
MAX_COMMITS = 400


def _content_at(sqlrepo, commit: Commit, path: str) -> bytes | None:
    """محتوى الملف عند التزام معين — KeyError إن غاب المسار، None إن لم يكن ملفاً."""
    tree = sqlrepo.object_store[commit.tree]
    mode, blob_sha = tree.lookup_path(
        sqlrepo.object_store.__getitem__, path.strip("/").encode())
    blob = sqlrepo.object_store[blob_sha]
    if not isinstance(blob, Blob):
        return None
    return blob.data


def blame_file(sqlrepo, ref: str, path: str,
               max_commits: int = MAX_COMMITS) -> dict:
    """إسناد كل سطر من الملف إلى آخر التزام غيّره (عبر سلسلة الأب الأول)."""
    head_sha = resolve_ref(sqlrepo, ref)
    head_commit = get_commit(sqlrepo, head_sha)

    # شيفرة الملف عند الرأس — مسار مفقود يرفع KeyError (→ 404)
    head_data = _content_at(sqlrepo, head_commit, path)
    if head_data is None:
        raise ValueError(f"المسار '{path}' ليس ملفاً في المرجع '{ref}'.")
    if b"\x00" in head_data[:8192]:
        raise ValueError("الملف ثنائي — blame متاح للملفات النصية فقط.")
    if len(head_data) > MAX_FILE_BYTES:
        raise ValueError("الملف أكبر من حد blame (512KB).")

    # سلسلة الأب الأول من الرأس حتى الجذر (بحد أقصى)
    chain: list[Commit] = []
    sha: str | None = head_sha
    while sha and len(chain) < max_commits:
        try:
            commit = get_commit(sqlrepo, sha)
        except KeyError:
            break
        chain.append(commit)
        sha = commit.parents[0].decode() if commit.parents else None
    if not chain:
        raise KeyError("لا التزامات لهذا المرجع.")

    cur = head_data.splitlines()
    owners: list[Commit | None] = [None] * len(cur)
    # خريطة موضع المحتوى الجاري → موضع سطر الرأس (لحفظ الإسناد النهائي)
    idx_map: list[int] = list(range(len(cur)))
    head_owners: list[Commit | None] = [None] * len(cur)

    for idx, commit in enumerate(chain):
        if commit.parents:
            try:
                parent = get_commit(sqlrepo, commit.parents[0].decode())
                p_data = _content_at(sqlrepo, parent, path)
            except KeyError:
                break
        else:
            p_data = b""
        if p_data is None:
            # حُذف الملف عند الأب (أعيد إنشاؤه لاحقاً) — انسب ما تبقى ثم توقف
            p_lines = []
        else:
            p_lines = p_data.splitlines()
        sm = difflib.SequenceMatcher(None, p_lines, cur, autojunk=False)
        ops = sm.get_opcodes()
        for tag, _i1, _i2, j1, j2 in ops:
            if tag in ("insert", "replace"):
                for j in range(j1, j2):
                    if owners[j] is None:
                        owners[j] = commit
                        hj = idx_map[j]
                        if hj is not None:
                            head_owners[hj] = commit
        # الانتقال لمستوى الأب: مصفوفات محاذاة لمواضع p_lines كاملةً —
        # المواضع غير المتساوية (مستبدلة/محذوفة نحو الرأس) بلا مالك ولا فهرس رأس
        carried: list[Commit | None] = [None] * len(p_lines)
        carried_map: list[int | None] = [None] * len(p_lines)
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal":
                for off in range(i2 - i1):
                    carried[i1 + off] = owners[j1 + off]
                    carried_map[i1 + off] = idx_map[j1 + off]
        owners, idx_map = carried, carried_map
        cur = p_lines
        if not cur:
            break

    head = chain[0]
    for j, o in enumerate(head_owners):
        if o is None:  # نظرياً نادر — fallback آمن لرأس المرجع
            head_owners[j] = head

    # مخرجات مدمجة: كائن الالتزام مرة واحدة + إشارات الأسطر إليه
    commits: dict[str, dict] = {}
    lines: list[dict] = []
    for j, o in enumerate(head_owners):
        osha = o.id.decode()
        if osha not in commits:
            from apps.gitengine.browse import _parse_ident

            ident = _parse_ident(o.author)
            commits[osha] = {
                "sha": osha,
                "author": ident["name"],
                "email": ident["email"],
                "date": o.author_time,
                "message": o.message.decode("utf-8", "replace")
                    .strip().splitlines()[0][:120] if o.message.strip() else "",
            }
        lines.append({"no": j + 1, "c": osha})

    return {
        "ref": ref,
        "path": path,
        "commit": head_sha,
        "commits": list(commits.values()),
        "lines": lines,
        "truncated": len(chain) >= max_commits,
    }
