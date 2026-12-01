"""عمليات تخزين كائنات Git داخل قواعد تجمع التخزين عبر SQLAlchemy.

جدول موحد `git_objects` يُنشأ تلقائياً في كل قاعدة موصولة (مع `IF NOT EXISTS`
المدعومة، ومع احتياط الالتقاط الأخطاء للمحركات التي لا تدعمه مثل Oracle).
الأعمدة محمولة على كل المحركات عبر أنواع SQLAlchemy عامة:
  sha        CHAR(64)   (يدعم SHA-1 وSHA-256)
  repo_id    INTEGER
  obj_type   SMALLINT   (1=commit, 2=tree, 3=blob, 4=tag)
  size       INTEGER    الحجم المضغوط
  raw_size   INTEGER    الحجم الخام
  data       BLOB       المحتوى بعد zlib
  created_at DATETIME
"""
from __future__ import annotations

import logging
import zlib

import sqlalchemy as sa
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.dialects.mssql import VARBINARY
from sqlalchemy.exc import OperationalError, ProgrammingError

logger = logging.getLogger("gitforge.storage")

METADATA = sa.MetaData()

GIT_OBJECTS_TABLE = sa.Table(
    "git_objects",
    METADATA,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("sha", sa.String(64), nullable=False),
    sa.Column("repo_id", sa.Integer, nullable=False),
    sa.Column("obj_type", sa.SmallInteger, nullable=False),
    sa.Column("size", sa.Integer, nullable=False, default=0),
    sa.Column("raw_size", sa.Integer, nullable=False, default=0),
    sa.Column("data", sa.LargeBinary().with_variant(LONGBLOB, "mysql").with_variant(VARBINARY(None), "mssql"), nullable=False),
    sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    sa.PrimaryKeyConstraint("id", name="git_objects_pk"),
    sa.UniqueConstraint("repo_id", "sha", name="git_objects_repo_sha"),
    sa.Index("ix_git_objects_repo", "repo_id"),
)

# محركات SQLAlchemy المعتمدة لكل نوع موصول
SQLALCHEMY_DIALECTS = {
    "postgresql": "postgresql+psycopg2",
    "mysql": "mysql+pymysql",
    "mssql": "mssql+pymssql",
    "sqlite": "sqlite",
    "oracle": "oracle+oracledb",
}


def normalize_dsn(engine_kind: str, dsn: str) -> str:
    """تحويل DSN عام إلى صيغة SQLAlchemy الصحيحة مع تعريفات المحرك."""
    dsn = dsn.strip()
    if engine_kind == "sqlite":
        if dsn.startswith("sqlite:"):
            return dsn
        return f"sqlite:///{dsn}"
    for prefix in ("postgresql://", "postgres://", "mysql://", "mssql://", "oracle://"):
        if dsn.startswith(prefix):
            return SQLALCHEMY_DIALECTS[engine_kind] + "://" + dsn[len(prefix):]
    return dsn  # صيغة SQLAlchemy كاملة أصلاً مثل postgresql+psycopg2://


class BackendConnectionError(RuntimeError):
    """تعذر الاتصال بقاعدة موصولة."""


def connect(engine_kind: str, dsn: str):
    """إنشاء SQLAlchemy Engine (مع pool_pre_ping لصحة الاتصالات)."""
    url = normalize_dsn(engine_kind, dsn)
    try:
        return sa.create_engine(url, pool_pre_ping=True, future=True)
    except (OperationalError, ProgrammingError, ModuleNotFoundError, ValueError) as exc:
        raise BackendConnectionError(f"تعذر الاتصال بقاعدة التخزين: {exc}") from exc


def ensure_schema(engine) -> None:
    """إنشاء جدول الكائنات إن لم يكن موجوداً (محاولة إسقاط الخطأ الصامت)."""
    try:
        METADATA.create_all(engine, tables=[GIT_OBJECTS_TABLE], checkfirst=True)
    except (OperationalError, ProgrammingError) as exc:
        # بعض المحركات (Oracle) لا تدعم IF NOT EXISTS — تجاهل "موجود مسبقاً"
        msg = str(exc).lower()
        if "exists" in msg or "00955" in msg:
            return
        raise BackendConnectionError(f"تعذر تهيئة جدول الكائنات: {exc}") from exc


def insert_objects(engine, repo_id: int, rows: list[tuple[str, int, bytes]]) -> int:
    """إدخال مجموعة كائنات: [(sha, type_num, raw_data)] → بايت مضغوطة مكتوبة.

    العملية موجّهة للتكرار (idempotent): الكائنات الموجودة مسبقاً للمستودع نفسه
    تُتجاهل بدل رفع قيد التفرّد — حزم الدفع قد تحوي كائنات مستلمة سابقاً.
    """
    if not rows:
        return 0
    payload = []
    written = 0
    for sha, type_num, raw in rows:
        comp = zlib.compress(raw, 6)
        payload.append({
            "sha": sha, "repo_id": repo_id, "obj_type": type_num,
            "size": len(comp), "raw_size": len(raw), "data": comp,
        })
        written += len(comp)
    with engine.begin() as conn:
        # استبعاد الموجود مسبقاً — الاستعلام بهدف واحد لكل دفعة
        existing = conn.execute(
            sa.select(GIT_OBJECTS_TABLE.c.sha).where(
                GIT_OBJECTS_TABLE.c.repo_id == repo_id,
                GIT_OBJECTS_TABLE.c.sha.in_([p["sha"] for p in payload]),
            )
        ).scalars().all()
        if existing:
            have = set(existing)
            payload = [p for p in payload if p["sha"] not in have]
            if not payload:
                return 0
        conn.execute(sa.insert(GIT_OBJECTS_TABLE), payload)
    return written


def select_object(engine, repo_id: int, sha: str) -> tuple[int, bytes] | None:
    """قراءة كائن واحد → (type_num, raw) أو None."""
    stmt = sa.select(GIT_OBJECTS_TABLE.c.obj_type, GIT_OBJECTS_TABLE.c.data).where(
        GIT_OBJECTS_TABLE.c.repo_id == repo_id,
        GIT_OBJECTS_TABLE.c.sha == sha,
    )
    with engine.connect() as conn:
        row = conn.execute(stmt).first()
    if row is None:
        return None
    return int(row[0]), zlib.decompress(bytes(row[1]))


def select_objects_bulk(engine, repo_id: int, shas: list[str]) -> dict[str, tuple[int, bytes]]:
    """قراءة دفعة كائنات دفعة واحدة (لتوليد الحزم بكفاءة)."""
    out: dict[str, tuple[int, bytes]] = {}
    if not shas:
        return out
    stmt = sa.select(
        GIT_OBJECTS_TABLE.c.sha, GIT_OBJECTS_TABLE.c.obj_type, GIT_OBJECTS_TABLE.c.data
    ).where(GIT_OBJECTS_TABLE.c.repo_id == repo_id, GIT_OBJECTS_TABLE.c.sha.in_(shas))
    with engine.connect() as conn:
        for sha, obj_type, data in conn.execute(stmt):
            out[sha] = (int(obj_type), zlib.decompress(bytes(data)))
    return out


def select_all_shas(engine, repo_id: int) -> list[str]:
    """كل الشيفات المخزنة لمستودع في قاعدة معينة (للإحصاء والحذف)."""
    stmt = sa.select(GIT_OBJECTS_TABLE.c.sha).where(GIT_OBJECTS_TABLE.c.repo_id == repo_id)
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(stmt)]


def delete_repo_objects(engine, repo_id: int) -> None:
    """حذف كل كائنات مستودع من قاعدة موصولة."""
    with engine.begin() as conn:
        conn.execute(sa.delete(GIT_OBJECTS_TABLE).where(GIT_OBJECTS_TABLE.c.repo_id == repo_id))


def delete_objects(engine, repo_id: int, shas: list[str]) -> None:
    """حذف كائنات محددة (GC)."""
    if not shas:
        return
    with engine.begin() as conn:
        conn.execute(
            sa.delete(GIT_OBJECTS_TABLE).where(
                GIT_OBJECTS_TABLE.c.repo_id == repo_id, GIT_OBJECTS_TABLE.c.sha.in_(shas)
            )
        )


# ---------------------------------------------------------------------------
# استعلام حجم القاعدة الحقيقي لكل محرك (اختياري للتوثيق والمتابعة)
# ---------------------------------------------------------------------------
def probe_db_size(engine_kind: str, engine):
    """حجم قاعدة البيانات الفعلي حسب المحرك (قد يعيد None إن لم يُدعم)."""
    queries = {
        "postgresql": "SELECT pg_database_size(current_database())",
        "mysql": "SELECT SUM(data_length + index_length) FROM information_schema.tables "
                 "WHERE table_schema = DATABASE()",
        "mssql": "SELECT SUM(CAST(size AS BIGINT)) * 8192 FROM sys.database_files",
    }
    q = queries.get(engine_kind)
    if q is None:
        return None
    try:
        with engine.connect() as conn:
            row = conn.execute(sa.text(q)).first()
        return int(row[0]) if row and row[0] is not None else None
    except Exception as exc:  # pragma: no cover — يعتمد على الصلاحيات
        logger.warning("تعذر قياس حجم القاعدة: %s", exc)
        return None
