"""مخزن كائنات Git فوق قواعد SQL (بدل نظام الملفات).

`SqlObjectStore` يحقق واجهة `BaseObjectStore` من Dulwich، فيصبح بروتوكول
Git الذكي (clone/fetch/push) يعمل بالكامل فوق قواعد بيانات SQL عبر طبقة
تجمع التخزين في apps.storage (مع الحصص والتوزيع تلقائياً).
"""
from __future__ import annotations

import io
import logging
import tempfile
from typing import Iterable

from dulwich.object_store import BaseObjectStore, MissingObjectFinder, pack_objects_to_data
from dulwich.objects import ShaFile
from dulwich.pack import PackData, PackInflater, PackStreamCopier

from apps.core.exceptions import GitForgeError
from apps.storage import gitstore, pool

logger = logging.getLogger("gitforge.gitengine")

BULK_CHUNK = 512  # عدد الكائنات في قراءة الدُفعات لتوليد الحزم


def sha_to_hex_bytes(raw: bytes) -> bytes:
    """سداسي bytes من sha خام (متوافق مع كل إصدارات Dulwich)."""
    import binascii

    return binascii.hexlify(raw)


class SqlObjectStore(BaseObjectStore):
    """ObjectStore يحفظ كائنات Git في قواعد SQL عبر تجمع التخزين."""

    def __init__(self, repo):
        # repo هنا كائن Django: repos.models.Repository
        super().__init__()
        self.dj_repo = repo

    # ------------------------------------------------------------------
    # القراءة
    # ------------------------------------------------------------------
    def get_raw(self, name) -> tuple[int, bytes]:
        if isinstance(name, bytes):
            if len(name) == self.object_format.oid_length:
                # sha خام ثنائي → حوّله إلى نص سداسي
                name = sha_to_hex_bytes(name).decode("ascii")
            else:
                name = name.decode("ascii", "replace")
        hexsha = str(name).lower()
        found = pool.read_object(self.dj_repo, hexsha)
        if found is None:
            raise KeyError(hexsha)
        return found[0], found[1]

    def __contains__(self, name) -> bool:
        hexsha = name.decode() if isinstance(name, bytes) else str(name)
        from apps.storage.models import GitObjectIndex

        return GitObjectIndex.objects.filter(repo=self.dj_repo, sha=hexsha.lower()).exists()

    def __getitem__(self, sha1):
        """تطبيع المدخلات إلى الشكل الخام (raw 20 بايت) ثم بناء الكائن.

        (مسار السلسلة الست عشرية في BaseObjectStore يقارن bytes مع str
        في الإصدارات الحالية من Dulwich — نتجاوز ذلك بالتحقق اليدوي
        وبإعادة كائن معرفه محسوب دائماً كـ bytes سداسي متسق.)
        """
        from dulwich.objects import ChecksumMismatch, ShaFile, hex_to_sha

        if isinstance(sha1, str):
            sha1 = sha1.lower()
        elif isinstance(sha1, bytes) and len(sha1) == self.object_format.hex_length:
            sha1 = sha1.decode("ascii").lower()
        if isinstance(sha1, str):
            raw = hex_to_sha(sha1)
        elif isinstance(sha1, bytes) and len(sha1) == self.object_format.oid_length:
            raw = sha1
        else:
            raise KeyError(sha1)
        type_num, uncomp = self.get_raw(raw)
        obj = ShaFile.from_raw_string(type_num, uncomp,
                                      object_format=self.object_format)
        # تحقق سلامة يدوي متسق الأنواع (bytes)
        computed = obj.get_id(self.object_format)
        if computed != sha_to_hex_bytes(raw):
            raise ChecksumMismatch(sha_to_hex_bytes(raw), computed)
        return obj

    def contains_loose(self, sha) -> bool:
        return sha in self

    def contains_packed(self, sha) -> bool:
        return sha in self

    def __iter__(self):
        from apps.storage.models import GitObjectIndex

        return iter(
            GitObjectIndex.objects.filter(repo=self.dj_repo).values_list("sha", flat=True)
        )

    def get_reachability_provider(self, prefer_bitmaps: bool = True):
        from dulwich.object_store import GraphTraversalReachability

        return GraphTraversalReachability(self)

    # ------------------------------------------------------------------
    # الكتابة — تمر عبر تجمع التخزين (اختيار قاعدة + حصة + فهرس)
    # ------------------------------------------------------------------
    def add_object(self, obj: ShaFile) -> None:
        raw = obj.as_raw_string()
        pool.write_objects(
            self.dj_repo, [(obj.id.decode().lower(), obj.type_num, raw)]
        )

    def add_objects(self, objects, progress=None):
        rows = []
        for obj, _path in objects:
            rows.append((obj.id.decode().lower(), obj.type_num, obj.as_raw_string()))
        pool.write_objects(self.dj_repo, rows)
        return None

    def add_raw_objects(self, raw_objects: Iterable[tuple[str, int, bytes]]) -> None:
        """إدخال مباشر: [(hexsha, type_num, raw)] — أسرع عند فك حزمة."""
        pool.write_objects(self.dj_repo, list(raw_objects))

    # ------------------------------------------------------------------
    # استقبال حزمة دفع (receive-pack)
    # ------------------------------------------------------------------
    def add_thin_pack(self, read_all, read_some, progress=None, *, max_input_size=None):
        """فك حزمة واردة (قد تكون thin بأشارة لكائنات خارجية) إلى كائنات SQL."""
        if max_input_size:
            from dulwich.object_store import _bound_read_callables

            read_all, read_some = _bound_read_callables(read_all, read_some, max_input_size)

        with tempfile.SpooledTemporaryFile(
            max_size=8 * 1024 * 1024, prefix="gitforge-incoming-"
        ) as f:
            copier = PackStreamCopier(
                self.object_format.hash_func, read_all, read_some, f
            )
            copier.verify(progress=progress)
            f.flush()
            size = f.tell()
            f.seek(0)
            with PackData.from_file(f, self.object_format, size) as pd:
                count = len(pd)
                inflater = PackInflater.for_pack_data(pd, self.get_raw)
                rows = [
                    (obj.id.decode().lower(), obj.type_num, obj.as_raw_string())
                    for obj in inflater
                ]
        # كتابة دفعة واحدة (حصة + فهرس + بيانات)
        pool.write_objects(self.dj_repo, rows)
        logger.info("استُلمت حزمة من %d كائن إلى %s", count, self.dj_repo.slug)
        return None

    # ------------------------------------------------------------------
    # توليد حزمة للعميل (upload-pack) — قراءة مجمّعة أسرع من كائن-كائن
    # ------------------------------------------------------------------
    def generate_pack_data(self, have, want, *, shallow=None, progress=None, ofs_delta=True):
        finder = MissingObjectFinder(
            self, haves=have, wants=want, shallow=shallow, progress=progress
        )
        items = list(finder)
        if not items:
            return 0, iter(())

        def object_stream():
            for i in range(0, len(items), BULK_CHUNK):
                chunk = items[i:i + BULK_CHUNK]
                shas = [oid.decode().lower() if isinstance(oid, bytes) else oid
                        for oid, _ in chunk]
                bulk = pool.read_objects_bulk(self.dj_repo, shas)
                for oid, path in chunk:
                    hexsha = oid.decode().lower() if isinstance(oid, bytes) else oid
                    type_num, raw = bulk[hexsha]
                    sha_file = ShaFile.from_raw_string(
                        type_num, raw, object_format=self.object_format
                    )
                    yield sha_file, path

        return pack_objects_to_data(list(object_stream()), ofs_delta=ofs_delta, progress=progress)

    def close(self) -> None:  # pragma: no cover
        pass


class RepoQuotaError(GitForgeError):
    """ممتلئ: يُحوَّل لرفض الدفع مع رسالة واضحة."""
