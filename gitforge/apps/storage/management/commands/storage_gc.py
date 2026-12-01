"""أمر storage_gc: حذف الكائنات اليتيمة (غير الواصلة لأي مرجع).

تفيد بعد دفعات فشلت في منتصفها (فُكَّت الحزمة ثم رُفض تحديث المراجع)،
أو بعد حذف فروع قديمة. تعيد المساحة المحررة لعدادات كل قاعدة.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.gitengine.browse import _all_ancestors, get_commit, resolve_ref
from apps.gitengine.models import GitRef
from apps.gitengine.repo import SqlRepo
from apps.repos.models import Repository
from apps.storage import gitstore, pool
from apps.storage.models import GitObjectIndex, StorageBackend


class Command(BaseCommand):
    help = "حذف كائنات Git اليتيمة غير الواصلة لأي مرجع وإرجاع المساحة للعدادات"

    def add_arguments(self, parser):
        parser.add_argument("--repo", help="حصر التنظيف على مستودع محدد (owner/name)")

    def handle(self, *args, **options):
        repos = Repository.objects.filter(is_active=True)
        if options.get("repo"):
            owner, _, name = options["repo"].rpartition("/")
            repos = repos.filter(
                owner_user__username=owner or owner, name=name,
            ) | repos.filter(owner_org__name=owner, name=name)
        total_freed = 0
        for repo in repos:
            freed = self._gc_repo(repo)
            if freed:
                self.stdout.write(self.style.SUCCESS(f"✔ {repo.slug}: حررت {freed} بايت"))
                total_freed += freed
        self.stdout.write(self.style.MIGRATE_HEADING(f"المجموع المحرر: {total_freed} بايت"))

    def _gc_repo(self, repo) -> int:
        sqlrepo = SqlRepo(repo)
        # اجمع كل الكائنات الواصلة من كل المراجع (بما فيها الوسوم)
        reachable: set[str] = set()
        for ref in GitRef.objects.filter(repo=repo):
            try:
                sha = ref.peeled or ref.sha
                commit = get_commit(sqlrepo, sha)
                ancestors = _all_ancestors(sqlrepo, commit.id.decode())
                reachable.update(ancestors)
            except (KeyError, Exception):  # noqa: BLE001 — مرجع مكسور لا يعيق التنظيف
                continue
        # أشجار وblobs الالتزامات الواصلة
        from dulwich.objects import Blob, Tree

        queue = []
        for sha in list(reachable):
            try:
                queue.append(get_commit(sqlrepo, sha).tree)
            except KeyError:
                continue
        while queue:
            tree_sha = queue.pop()
            hexsha = tree_sha.decode() if isinstance(tree_sha, bytes) else str(tree_sha)
            if hexsha in reachable:
                continue
            reachable.add(hexsha)
            try:
                tree = sqlrepo.object_store[tree_sha]
            except KeyError:
                continue
            if not isinstance(tree, Tree):
                continue
            for entry in tree.items():
                esha = entry.sha.decode() if isinstance(entry.sha, bytes) else str(entry.sha)
                if esha in reachable:
                    continue
                reachable.add(esha)
                try:
                    obj = sqlrepo.object_store[entry.sha]
                except KeyError:
                    continue
                if isinstance(obj, Tree):
                    queue.append(entry.sha)
                elif not isinstance(obj, Blob):
                    # وسم: قابل للقشر — لا نتبع (نادر في أشجار الالتزامات)
                    pass

        # اليتيمة = مفهرسة وغير واصلة
        orphans = []
        for entry in GitObjectIndex.objects.filter(repo=repo).only("sha", "size", "backend_id"):
            if entry.sha not in reachable:
                orphans.append(entry)
        if not orphans:
            return 0
        by_backend: dict[int, tuple[list[str], int]] = {}
        for e in orphans:
            shas, size = by_backend.get(e.backend_id, ([], 0))
            shas.append(e.sha)
            by_backend[e.backend_id] = (shas, size + e.size)
        freed_total = 0
        for backend_id, (shas, size) in by_backend.items():
            backend = StorageBackend.objects.filter(pk=backend_id).first()
            if backend is None:
                continue
            try:
                gitstore.delete_objects(pool.engine_for(backend), repo.id, shas)
            except gitstore.BackendConnectionError:
                self.stdout.write(self.style.WARNING(
                    f"تعذر الحذف من {backend.name} — ستعاد المحاولة لاحقاً"))
                continue
            pool.release(backend_id, size, len(shas))
            freed_total += size
        GitObjectIndex.objects.filter(
            repo=repo, sha__in=[o.sha for o in orphans]
        ).exclude(sha__in=[]).delete()
        return freed_total
