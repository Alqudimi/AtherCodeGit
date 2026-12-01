"""ذاكرة تخزين مؤقت للقراءات الثقيلة مع إبطال آمن عند أي كتابة.

المبدأ: كل مستودع له «نسخة» عدّادية في الكاش؛ أي كتابة (دفع git، دمج طلب،
تفريخ، إنشاء فرع/وسم) ترفع النسخة فتُبطِل كل مفاتيح المستودع دفعة واحدة
دون حاجة لمسحها يدوياً. للنشر متعدد العمليات استبدل CACHES بذاكرة مشتركة
(Redis/Memcached) — نفس الواجهة تعمل دون تغيير.
"""
from __future__ import annotations

import json
import logging

from django.core.cache import cache

from apps.gitengine.signals import git_push, repo_deleted

logger = logging.getLogger("gitforge.gitengine")

DEFAULT_TTL = 300          # ثواني — قراءات الشجرات والالتزامات
HEAVY_TTL = 900            # إحصاءات ثقيلة (مساهمون، بحث، لغات)
MAX_CACHED_BYTES = 1024 * 1024  # لا نخزّن قيماً أكبر من ذلك (حماية ذاكرة)


def _version_key(repo_pk: int) -> str:
    return f"gf:r{repo_pk}:ver"


def repo_version(repo_pk: int) -> int:
    """نسخة الكاش الحالية للمستودع (1 إن لم توجد)."""
    v = cache.get(_version_key(repo_pk))
    return int(v) if v else 1


def bump_repo(repo) -> None:
    """رفع نسخة كاش المستودع — يُبطِل كل مفاتيحه فوراً."""
    try:
        pk = repo.pk if not isinstance(repo, int) else repo
    except AttributeError:  # pragma: no cover
        return
    key = _version_key(pk)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 2, None)


def cached_read(repo, kind: str, key: str, fn, *, ttl: int = DEFAULT_TTL,
                max_bytes: int = MAX_CACHED_BYTES):
    """قراءة عبر الكاش: key يشمل كل المعاملات المؤثرة على الناتج.

    إن كان الناتج أكبر من max_bytes (بعد التسلسل) يُحسب ويُعاد دون تخزين.
    """
    ver = repo_version(repo.pk)
    k = f"gf:r{repo.pk}:v{ver}:{kind}:{key}"
    val = cache.get(k)
    if val is not None:
        return val
    val = fn()
    if max_bytes and val is not None:
        try:
            if len(json.dumps(val, default=str)) > max_bytes:
                return val
        except (TypeError, ValueError):  # pragma: no cover
            return val
    cache.set(k, val, ttl)
    return val


# ---------------------------------------------------------------------------
# إبطال آلي عند الإشارات
# ---------------------------------------------------------------------------
def _on_push(sender, repo, **kwargs):
    bump_repo(repo)


def _on_repo_deleted(sender, repo, **kwargs):
    try:
        bump_repo(repo)
    except Exception:  # pragma: no cover — الحذف قد يجد الكائن مقيناً
        pass


def connect() -> None:
    git_push.connect(_on_push, dispatch_uid="gitcache.on_push")
    repo_deleted.connect(_on_repo_deleted, dispatch_uid="gitcache.on_repo_deleted")
