"""حاوية مراجع SQL + مستودع Git افتراضي يخدم بروتوكول Dulwich الذكي.

`SqlRefsContainer` يخزن الفروع/الوسوم في جدول GitRef (قاعدة التحكم) مع فرض
سياسات حماية الفروع، و`SqlRepo` يوفّر الواجهة التي يطلبها معالجات Dulwich
(object_store / refs / object_format / get_peeled ...).
"""
from __future__ import annotations

import fnmatch
import logging

from dulwich.refs import DictRefsContainer, SYMREF, ZERO_SHA, check_ref_format
from dulwich.object_store import peel_sha
from dulwich.object_format import DEFAULT_OBJECT_FORMAT
from dulwich.errors import GitProtocolError

from apps.gitengine.store import SqlObjectStore

logger = logging.getLogger("gitforge.gitengine")


class BranchProtectionError(GitProtocolError):
    """رفض تحديث مرجع بسبب سياسة حماية الفرع."""


class SqlRefsContainer(DictRefsContainer):
    """مراجع في قاعدة التحكم + فرض حماية الفروع عند الكتابة."""

    def __init__(self, dj_repo, object_store):
        from apps.gitengine.models import GitRef

        refs = {
            r.name.encode(): r.sha.encode()
            for r in GitRef.objects.filter(repo=dj_repo)
        }
        # HEAD يشير للفرع الافتراضي (مطلوب للإعلان عند clone)
        refs[b"HEAD"] = SYMREF + f"refs/heads/{dj_repo.default_branch}".encode()
        super().__init__(refs)
        self.dj_repo = dj_repo
        self.object_store = object_store
        # خريطة peeled للوسوم (عند الإعلان يقارن git الوسم المباشر)
        for name, sha in list(refs.items()):
            if name.startswith(b"refs/tags/") and sha in object_store:
                try:
                    unpeeled, peeled = peel_sha(object_store, sha)
                    if peeled.id != unpeeled.id:
                        self._peeled[name] = peeled.id
                except KeyError:
                    pass

    # ------------------------------------------------------------------
    # حماية الفروع
    # ------------------------------------------------------------------
    def _protection_for(self, ref_name: bytes):
        from apps.gitengine.models import BranchProtection

        for p in BranchProtection.objects.filter(repo=self.dj_repo):
            if p.matches(ref_name.decode()):
                return p
        return None

    def _check_protection(self, ref_name: bytes, old: bytes | None, new: bytes | None):
        """رفض عمليات خطرة على الفروع المحمية."""
        from dulwich.objects import Commit

        protection = self._protection_for(ref_name)
        if protection is None:
            return
        ref = ref_name.decode()
        if not ref.startswith("refs/heads/"):
            return
        # حذف فرع محمي
        if new in (None, ZERO_SHA):
            if not protection.allow_deletion:
                raise BranchProtectionError(
                    f"الفرع '{ref}' محمي: الحذف غير مسموح."
                )
            return
        # الدفع الإجباري: old ليس أباً لـ new
        if old not in (None, ZERO_SHA):
            is_ancestor = False
            try:
                is_ancestor = _is_ancestor(self.object_store, old.decode(), new.decode())
            except KeyError:
                pass
            if not is_ancestor and not protection.allow_force_push:
                raise BranchProtectionError(
                    f"الفرع '{ref}' محمي: الدفع الإجباري غير مسموح."
                )

    # ------------------------------------------------------------------
    # كتابة مع مزامنة قاعدة البيانات
    # ------------------------------------------------------------------
    def set_if_equals(self, name, old_ref, new_ref, **kwargs):
        check_ref_format(name)
        if old_ref is not None and self._refs.get(name, ZERO_SHA) != old_ref:
            return False
        self._check_protection(name, old_ref, new_ref)
        ok = super().set_if_equals(name, old_ref, new_ref, **kwargs)
        self._db_set(name.decode(), new_ref.decode())
        return ok

    def set_symbolic_ref(self, name, other, **kwargs):
        raise GitProtocolError("تغيير HEAD الرمزي غير مسموح عبر HTTP.")

    def remove_if_equals(self, name, old_ref, **kwargs):
        check_ref_format(name)
        if old_ref is not None and self._refs.get(name, ZERO_SHA) != old_ref:
            return False
        self._check_protection(name, old_ref, None)
        ok = super().remove_if_equals(name, old_ref, **kwargs)
        self._db_delete(name.decode())
        return ok

    def _db_set(self, name: str, sha: str) -> None:
        from apps.gitengine.models import GitRef

        peeled = ""
        try:
            if name.startswith("refs/tags/"):
                unpeeled, pl = peel_sha(self.object_store, sha.encode())
                if pl.id != unpeeled.id:
                    peeled = pl.id.decode()
        except KeyError:
            pass
        GitRef.objects.update_or_create(
            repo=self.dj_repo, name=name,
            defaults={"sha": sha, "peeled": peeled},
        )

    def _db_delete(self, name: str) -> None:
        from apps.gitengine.models import GitRef

        GitRef.objects.filter(repo=self.dj_repo, name=name).delete()


def _is_ancestor(store, ancestor_hex: str, descendant_hex: str) -> bool:
    """هل الكائن ancestor أباً (سلفاً) للكائن descendant؟"""
    if ancestor_hex == descendant_hex:
        return True
    from dulwich.objects import Commit

    seen = set()
    stack = [descendant_hex]
    while stack:
        sha = stack.pop()
        if sha in seen:
            continue
        seen.add(sha)
        type_num, raw = store.get_raw(sha.encode())
        if type_num != Commit.type_num:
            continue
        commit = Commit.from_raw_string(type_num, raw)
        for parent in commit.parents:
            parent_hex = parent.decode() if isinstance(parent, bytes) else parent
            if parent_hex == ancestor_hex:
                return True
            stack.append(parent_hex)
        if len(seen) > 100_000:  # حماية من المستودعات الضخمة
            break
    return False


class _MinimalConfig:
    """تهيئة تكوين متسقة مع ما يطلبه معالج receive-pack."""

    def get(self, section, name):
        raise KeyError(name)


class SqlRepo:
    """مستودع Git فوق SQL يحقق واجهة BackendRepo في Dulwich."""

    def __init__(self, dj_repo):
        self.dj_repo = dj_repo
        self.object_store = SqlObjectStore(dj_repo)
        self.refs = SqlRefsContainer(dj_repo, self.object_store)
        self.object_format = DEFAULT_OBJECT_FORMAT
        self.hooks = {}

    def get_peeled(self, name):
        return self.refs.get_peeled(name)

    def get_refs(self):
        """مراجع محلولة (HEAD يُحل إلى شيف الفرع الافتراضي)."""
        return self.refs.as_dict()

    def get_config_stack(self):
        return _MinimalConfig()

    def parents_provider(self):
        """ما يحتاجه dulwich.graph (find_merge_base / can_fast_forward)."""
        from dulwich.repo import ParentsProvider

        return ParentsProvider(self.object_store)

    def find_missing_objects(self, determine_wants, graph_walker, progress=None, *,
                             get_tagged=None, depth=None):
        """نسخة من منطق dulwich.repo.Repo.find_missing_objects فوق مخزن SQL.

        يطبق نفس الترتيب: تصفية المراجع المفقودة → determine_wants →
        shallow → find_common_revisions → MissingObjectFinder.
        """
        from dulwich.object_store import MissingObjectFinder, find_shallow
        from dulwich.repo import ParentsProvider

        all_refs = self.get_refs()
        refs = {ref: sha for ref, sha in all_refs.items() if sha in self.object_store}

        wants = determine_wants(refs, depth)
        if not isinstance(wants, list):
            raise TypeError("determine_wants() did not return a list")

        current_shallow = set(getattr(graph_walker, "shallow", set()))
        unshallow: set = set()
        if depth not in (None, 0):
            shallow, not_shallow = find_shallow(self.object_store, wants, depth)
            walker_shallow = getattr(graph_walker, "shallow", None)
            if walker_shallow is not None:
                unshallow = not_shallow & current_shallow
                walker_shallow.update(shallow - not_shallow)
                walker_shallow.difference_update(unshallow)
                new_shallow = walker_shallow - current_shallow
                setattr(graph_walker, "unshallow", unshallow)
                update_shallow = getattr(graph_walker, "update_shallow", None)
                if update_shallow is not None:
                    update_shallow(new_shallow, unshallow)
        else:
            unshallow = getattr(graph_walker, "unshallow", set())

        if wants == []:
            if getattr(graph_walker, "shallow", set()) or unshallow:
                return None
            return MissingObjectFinder(self.object_store, haves=[], wants=[])

        haves = self.object_store.find_common_revisions(graph_walker)
        if getattr(graph_walker, "shallow", set()) or unshallow:
            haves = []

        parents_provider = ParentsProvider(
            self.object_store,
            shallows=getattr(graph_walker, "shallow", current_shallow),
        )

        def get_parents(commit):
            return parents_provider.get_parents(commit.id, commit)

        return MissingObjectFinder(
            self.object_store,
            haves=haves,
            wants=wants,
            shallow=getattr(graph_walker, "shallow", set()),
            progress=progress,
            get_tagged=get_tagged,
            get_parents=get_parents,
        )

    def get_named_file(self, path):  # للبروتوكول الدumb فقط — غير مدعوم
        return None

    # ---------- واجهات عالية المستوى تستخدمها بقية التطبيقات ----------
    def default_branch_head(self) -> str | None:
        """شيف رأس الفرع الافتراضي."""
        entry = self.refs._refs.get(b"HEAD")
        if not entry or not entry.startswith(SYMREF):
            return None
        target = entry[len(SYMREF):]
        sha = self.refs._refs.get(target)
        return sha.decode() if sha else None

    def branch_commits(self, ref_name: str, limit: int = 50):
        """كائنات Commit من رأس مرجع (الأحدث أولاً)."""
        from dulwich.objects import Commit

        sha = self.refs._refs.get(ref_name.encode())
        if not sha:
            return []
        commits, seen, stack = [], set(), [sha.decode()]
        while stack and len(commits) < limit:
            hexsha = stack.pop(0)
            if hexsha in seen:
                continue
            seen.add(hexsha)
            type_num, raw = self.object_store.get_raw(hexsha.encode())
            if type_num != Commit.type_num:
                continue
            commit = Commit.from_raw_string(type_num, raw)
            commits.append(commit)
            stack.extend(p.decode() for p in commit.parents)
        return commits
