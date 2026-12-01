"""مدير تجمع التخزين: التوزيع، الحصص، الصحة، والإحصاء.

المساحة الكلية المتاحة = مجموع حدود القواعد النشطة (القاعدة بلا حد
تُحتسب بلا سقف). عند كتابة كائن جديد:
  1. يفضل قاعدة المستودع "الرئيسية" إن كان لديها متسع.
  2. وإلا توزَّع على بقية القواعد النشطة حسب الأولوية والمساحة الحرة.
  3. إن امتلأت القاعدة الرئيسية يُكمل التوزيع على غيرها (spill).
  4. إن لم تبقَ أي مساحة يُرفض الإدخال بخطأ واضح.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models import F

from apps.core.exceptions import BackendQuotaExceededError, StoragePoolFullError
from apps.storage import gitstore
from apps.storage.models import StorageBackend

logger = logging.getLogger("gitforge.storage")

# ذاكرة مؤقتة للمحركات داخل العملية الواحدة
_engines: dict[int, object] = {}

# أخطاء مستوى الاتصال التي تستوجب تجاوز القاعدة إلى المرشح التالي
_CONNECTION_EXC = (gitstore.BackendConnectionError,
                   __import__("sqlalchemy").exc.OperationalError,
                   __import__("sqlalchemy").exc.InvalidatePoolError)


def engine_for(backend: StorageBackend):
    """SQLAlchemy Engine مخبأ لكل قاعدة (pool_pre_ping للصحة)."""
    cached = _engines.get(backend.pk)
    if cached is not None:
        return cached
    engine = gitstore.connect(backend.engine, backend.get_dsn())
    gitstore.ensure_schema(engine)
    _engines[backend.pk] = engine
    return engine


def forget_engine(backend_id: int) -> None:
    _engines.pop(backend_id, None)


def _drop_engine(backend: StorageBackend, exc: Exception) -> None:
    """إسقاط المحرك المخبأ وتعليم القاعدة معطلة — لم لا يعاد الاتصال لاحقاً."""
    engine = _engines.pop(backend.pk, None)
    if engine is not None:
        try:
            engine.dispose()
        except Exception:  # pragma: no cover
            pass
    backend.health = "down"
    backend.last_error = str(exc)[:2000]
    try:
        backend.save(update_fields=["health", "last_error"])
    except Exception:  # pragma: no cover
        pass
    logger.warning("القاعدة '%s' غير متاحة — سقط محركها من الكاش: %s",
                   backend.name, exc)


def active_backends():
    return list(StorageBackend.objects.filter(is_active=True).order_by("priority", "id"))


def has_room(backend: StorageBackend, needed: int = 0) -> bool:
    limit = backend.effective_limit
    return limit is None or backend.used_bytes + needed <= limit


def pick_backend(repo, needed: int = 0) -> StorageBackend:
    """اختيار قاعدة لكتابة كائنات جديدة: الرئيسية أولاً ثم التوزيع."""
    return ordered_candidates(repo, needed)[0]


def ordered_candidates(repo, needed: int = 0) -> list[StorageBackend]:
    """مرشحو الكتابة مرتّبين: الصحيحة أولاً ثم الرئيسية ثم الأكبر متسعاً."""
    candidates = [b for b in active_backends() if has_room(b, needed)]
    if not candidates:
        raise StoragePoolFullError(
            "امتلأ تجمع التخزين بالكامل ولم تبقَ مساحة في أي قاعدة موصولة."
        )
    # تفضيل القواعد الصحيحة — القاعدة المعطلة آخر من يُجرب
    healthy = [b for b in candidates if b.health != "down"]
    if healthy:
        candidates = healthy

    def sort_key(b):
        main = 0 if (repo.storage_backend_id and b.pk == repo.storage_backend_id) else 1
        free = b.free_bytes
        return (main, 0 if free is None else 1, -free if free is not None else 0,
                b.priority, b.pk)

    return sorted(candidates, key=sort_key)


def allocate(repo, size: int) -> StorageBackend:
    """حجز مساحة لكتابة كائنات: يختار قاعدة ويحدّث عدادها بشكل ذرّي."""
    backend = pick_backend(repo, size)
    with transaction.atomic():
        locked = StorageBackend.objects.select_for_update().get(pk=backend.pk)
        limit = locked.effective_limit
        if limit is not None and locked.used_bytes + size > limit:
            raise BackendQuotaExceededError(
                f"تجاوزت القاعدة '{locked.name}' حصتها ({limit} بايت)."
            )
        locked.used_bytes += size
        locked.objects_count += 1
        locked.health = "ok"
        locked.save(update_fields=["used_bytes", "objects_count", "health"])
    return backend


def release(backend_id: int, size: int, count: int = 1) -> None:
    """إرجاع مساحة بعد حذف كائنات."""
    if size <= 0 and count <= 0:
        return
    StorageBackend.objects.filter(pk=backend_id).update(
        used_bytes=F("used_bytes") - size,
        objects_count=F("objects_count") - count,
    )


def write_objects(repo, rows: list[tuple[str, int, bytes]]) -> dict:
    """كتابة مجموعة كائنات عبر تجمع التخزين مع فرض الحصص.

    rows: [(sha, type_num, raw_bytes)] — تُدرَج في القاعدة المختارة،
    ويُسجَّل الفهرس في قاعدة التحكم، وتُحدَّث عدادات الحصة.
    تعيد {'backend': StorageBackend, 'bytes': written, 'count': n}.
    """
    if not rows:
        return {"backend": None, "bytes": 0, "count": 0}
    total = sum(len(r[2]) for r in rows)
    last_exc: Exception | None = None
    for backend in ordered_candidates(repo, total):
        try:
            engine = engine_for(backend)
            written = gitstore.insert_objects(engine, repo.id, rows)
        except _CONNECTION_EXC as exc:
            # قاعدة معطلة (خادم سقط/اتصال ميت) — أِسقِط محركها وجرّب التالية
            _drop_engine(backend, exc)
            last_exc = exc
            continue
        break
    else:
        raise StoragePoolFullError(
            "تعذر الكتابة: لا توجد قاعدة تخزين متاحة حالياً (كل القواعد المطلوبة معطلة "
            f"أو ممتلئة). آخر خطأ: {last_exc}") from last_exc
    if written != total:  # ضغط يفوق التقدير — صحّح الفرق (لا يحدث عملياً)
        written = total
    try:
        with transaction.atomic():
            locked = StorageBackend.objects.select_for_update().get(pk=backend.pk)
            limit = locked.effective_limit
            if limit is not None and locked.used_bytes + written > limit:
                raise BackendQuotaExceededError(
                    f"تجاوزت القاعدة '{locked.name}' حصتها أثناء الكتابة الفعلية."
                )
            locked.used_bytes += written
            locked.objects_count += len(rows)
            locked.health = "ok"
            locked.save(update_fields=["used_bytes", "objects_count", "health"])
    except BackendQuotaExceededError:
        # تراجع كامل: احذف البيانات المدرجة لتجنب اليتيمة غير المفهرسة
        try:
            gitstore.delete_objects(engine, repo.id, [r[0] for r in rows])
        except Exception:  # pragma: no cover
            logger.warning("تعذر تراجع الحذف في %s — نظّف عبر storage_gc", backend.name)
        raise

    from apps.storage.models import GitObjectIndex

    idx = [
        GitObjectIndex(
            repo=repo, sha=sha, obj_type=type_num,
            size=len(raw), raw_size=len(raw), backend=backend,
        )
        for sha, type_num, raw in rows
    ]
    GitObjectIndex.objects.bulk_create(idx, batch_size=500, ignore_conflicts=True)
    return {"backend": backend, "bytes": written, "count": len(rows)}


def read_object(repo, sha: str) -> tuple[int, bytes] | None:
    """قراءة كائن عبر الفهرس → القاعدة الصحيحة."""
    from apps.storage.models import GitObjectIndex

    entry = GitObjectIndex.objects.select_related("backend").filter(repo=repo, sha=sha).first()
    if entry is None:
        return None
    try:
        engine = engine_for(entry.backend)
    except gitstore.BackendConnectionError as exc:
        entry.backend.health = "down"
        entry.backend.last_error = str(exc)[:2000]
        entry.backend.save(update_fields=["health", "last_error"])
        raise
    try:
        return gitstore.select_object(engine, repo.id, sha)
    except _CONNECTION_EXC as exc:
        _drop_engine(entry.backend, exc)
        raise gitstore.BackendConnectionError(str(exc)) from exc


def read_objects_bulk(repo, shas: list[str]) -> dict[str, tuple[int, bytes]]:
    """قراءة دفعة كائنات (مجمّعة حسب القاعدة)."""
    from apps.storage.models import GitObjectIndex

    out: dict[str, tuple[int, bytes]] = {}
    if not shas:
        return out
    entries = GitObjectIndex.objects.select_related("backend").filter(repo=repo, sha__in=shas)
    by_backend: dict[int, list[str]] = {}
    for e in entries:
        by_backend.setdefault(e.backend_id, []).append(e.sha)
    for backend_id, shas_group in by_backend.items():
        backend = StorageBackend.objects.get(pk=backend_id)
        engine = engine_for(backend)
        try:
            out.update(gitstore.select_objects_bulk(engine, repo.id, shas_group))
        except _CONNECTION_EXC as exc:
            _drop_engine(backend, exc)
            raise gitstore.BackendConnectionError(str(exc)) from exc
    return out


def copy_repo_objects(src, dst) -> int:
    """انسخ كل كائنات Git من مستودع إلى آخر (أساس التفريخ الحقيقي).

    تُقرأ الكائنات من قواعد المصدر عبر الفهرس وتُكتب إلى قواعد الوجهة
    عبر write_objects (فرض الحصص والتوزيع نفسه). تعيد عدد الكائنات المنسوخة.
    """
    from apps.storage.models import GitObjectIndex

    shas = list(GitObjectIndex.objects.filter(repo=src).values_list("sha", flat=True))
    copied = 0
    BATCH = 400
    for i in range(0, len(shas), BATCH):
        batch = shas[i:i + BATCH]
        objs = read_objects_bulk(src, batch)
        rows = [(sha, t, raw) for sha, (t, raw) in objs.items()]
        if rows:
            copied += write_objects(dst, rows)["count"]
    return copied


def delete_repo_objects(repo) -> int:
    """حذف كل كائنات مستودع من كل القواعد الموصولة؛ يعيد البايتات المحررة."""
    from apps.storage.models import GitObjectIndex

    per_backend: dict[int, tuple[int, int]] = {}
    for e in GitObjectIndex.objects.filter(repo=repo):
        size, count = per_backend.get(e.backend_id, (0, 0))
        per_backend[e.backend_id] = (size + e.size, count + 1)
    freed = 0
    for backend_id, (size, count) in per_backend.items():
        backend = StorageBackend.objects.filter(pk=backend_id).first()
        if backend is None:
            continue
        try:
            gitstore.delete_repo_objects(engine_for(backend), repo.id)
        except gitstore.BackendConnectionError as exc:
            logger.warning("تعذر حذف بيانات من %s: %s", backend.name, exc)
        release(backend_id, size, count)
        freed += size
    GitObjectIndex.objects.filter(repo=repo).delete()
    return freed


def pool_summary() -> dict:
    """ملخص التجمع: لكل قاعدة + المجموع الكلي."""
    rows = []
    total_limit = 0
    unlimited = False
    for b in StorageBackend.objects.all().order_by("priority", "id"):
        limit = b.effective_limit
        free = b.free_bytes
        rows.append({
            "id": b.pk, "name": b.name, "engine": b.engine,
            "is_active": b.is_active, "priority": b.priority,
            "limit_bytes": limit, "used_bytes": b.used_bytes,
            "free_bytes": free, "objects_count": b.objects_count,
            "is_full": b.is_full, "health": b.health,
        })
        if b.is_active:
            if limit is None:
                unlimited = True
            else:
                total_limit += limit
    return {
        "backends": rows,
        "total_limit_bytes": None if unlimited else total_limit,
        "total_used_bytes": sum(r["used_bytes"] for r in rows),
        "total_free_bytes": None if unlimited else max(0, total_limit - sum(
            (r["limit_bytes"] - r["free_bytes"]) or 0 for r in rows if r["limit_bytes"] is not None
        )),
        "unlimited_backends": sum(1 for r in rows if r["limit_bytes"] is None and r["is_active"]),
        "full_backends": sum(1 for r in rows if r["is_full"]),
    }


def probe_backend(backend: StorageBackend) -> dict:
    """قياس الحجم الفعلي للقاعدة وصحتها (لأمر storage_probe)."""
    try:
        engine = engine_for(backend)
    except gitstore.BackendConnectionError as exc:
        backend.health = "down"
        backend.last_error = str(exc)[:2000]
        backend.save(update_fields=["health", "last_error"])
        return {"backend": backend.name, "ok": False, "error": str(exc)}
    size = gitstore.probe_db_size(backend.engine, engine)
    backend.health = "down" if backend.is_full else "ok"
    backend.save(update_fields=["health"])
    return {"backend": backend.name, "ok": True, "db_size_bytes": size,
            "used_bytes": backend.used_bytes, "limit_bytes": backend.effective_limit}
