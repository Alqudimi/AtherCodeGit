"""إعدادات مشروع GitForge.

نواة خادم استضافة Git مشابه لـ GitHub/GitLab.
كل الإعدادات الحساسة تُقرأ من متغيرات البيئة أو ملف .env بجانب المشروع.
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# ملف .env اختياري (بدون مكتبات خارجية): KEY=VALUE لكل سطر
# ---------------------------------------------------------------------------
def _load_env_file() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    try:
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("'\"")
            os.environ.setdefault(key, value)
    except OSError:
        pass


_load_env_file()


def env(key: str, default=None):
    return os.environ.get(key, default)


def env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


def env_bool(key: str, default: bool = False) -> bool:
    return os.environ.get(key, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------------------
# الأمان الأساسي
# ---------------------------------------------------------------------------
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    "gitforge-insecure-dev-key-change-me-in-production-0f3a9c",
)

DEBUG = env_bool("GITFORGE_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in env("GITFORGE_ALLOWED_HOSTS", "*").split(",") if h.strip()]

# تشفير الأسرار المخزنة (DSN قواعد البيانات، أسرار الويبهوك...).
# إن لم يُحدَّد في البيئة يُولَّد مفتاح تلقائي في ملف بجانب المشروع بصلاحيات 0600.
GITFORGE_ENCRYPTION_KEY = env("GITFORGE_ENCRYPTION_KEY", "")


# ---------------------------------------------------------------------------
# قاعدة بيانات التحكم (Control Plane) — للمستخدمين/المنظمات/الفهرس/الميتاداتا.
# كائنات Git نفسها تُخزَّن في "تجمع التخزين" (Data Plane) عبر SQLAlchemy،
# راجع تطبيق storage. الصيغة المدعومة:
#   sqlite:///path/db.sqlite3
#   postgresql://user:pass@host:5432/db
#   mysql://user:pass@host:3306/db
#   mssql://user:pass@host:1433/db
# ---------------------------------------------------------------------------
def _parse_database_url(url: str) -> dict:
    # صيغ SQLite المدعومة:
    #   sqlite:///relative/path.db   sqlite:////absolute/path.db
    #   file:relative.db             file:///absolute.db   (نمط شائع في البيئات المستضافة)
    if url.startswith("sqlite:"):
        # sqlite:///a/b => نسبي؛ sqlite:////a/b => مطلق
        if url.startswith("sqlite:////"):
            path = url[len("sqlite:///"):]
        else:
            path = url[len("sqlite:///"):]
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": path if path.startswith("/") else str(BASE_DIR / path),
        }
    if url.startswith("file:"):
        path = url[len("file:"):]
        if path.startswith("//"):
            path = path.lstrip("/")
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": path if path.startswith("/") else str(BASE_DIR / path),
        }
    from urllib.parse import urlsplit, unquote

    parts = urlsplit(url)
    engines = {
        "postgres": "django.db.backends.postgresql",
        "postgresql": "django.db.backends.postgresql",
        "mysql": "django.db.backends.mysql",
        "mssql": "sql_server.pyodbc",
    }
    engine = engines.get(parts.scheme.split("+")[0])
    if engine is None:
        raise ImproperlyConfiguredError(f"محرك قاعدة بيانات غير مدعوم: {parts.scheme}")
    cfg = {
        "ENGINE": engine,
        "NAME": unquote(parts.path.lstrip("/")),
        "USER": unquote(parts.username or ""),
        "PASSWORD": unquote(parts.password or ""),
        "HOST": parts.hostname or "",
        "PORT": str(parts.port or ""),
        "OPTIONS": {},
    }
    if parts.scheme.startswith("mysql"):
        cfg["OPTIONS"] = {"charset": "utf8mb4"}
    if parts.scheme.startswith("mssql"):
        cfg["OPTIONS"] = {"driver": env("MSSQL_ODBC_DRIVER", "ODBC Driver 18 for SQL Server"),
                          "extra_params": "TrustServerCertificate=yes"}
    return cfg


class ImproperlyConfiguredError(Exception):
    pass


DATABASES = {
    "default": _parse_database_url(
        env("DATABASE_URL", f"sqlite:///{BASE_DIR / 'gitforge.sqlite3'}")
    )
}

# ---------------------------------------------------------------------------
# ذاكرة القراءات الثقيلة (شجرات/التزامات/إحصاءات/blame) — LocMem افتراضياً.
# للنشر متعدد العمليات: اضبط CACHES على Redis/Memcached بنفس المفاتيح.
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "gitforge-cache",
        "TIMEOUT": env_int("GITFORGE_CACHE_TTL", 600),
        "OPTIONS": {"MAX_ENTRIES": env_int("GITFORGE_CACHE_MAX_ENTRIES", 20000)},
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"

# مصادر مسموحة للواجهة الأمامية الثابتة (AtherCodeGit)
GITFORGE_CORS_ORIGINS = [h.strip() for h in env("GITFORGE_CORS_ORIGINS", "*").split(",") if h.strip()]

AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.TOTPModelBackend",
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    # تطبيقات GitForge
    "apps.core",
    "apps.accounts",
    "apps.storage",
    "apps.gitengine",
    "apps.repos",
    "apps.issues",
    "apps.pulls",
    "apps.webhooks",
    "apps.ci",
    "apps.notifications",
    "apps.api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # حماية GitForge
    "apps.core.middleware.RateLimitMiddleware",
    "apps.core.middleware.AuditMiddleware",
    "apps.core.middleware.CORSMiddleware",
]

ROOT_URLCONF = "gitforge.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "gitforge.wsgi.application"

LANGUAGE_CODE = "ar"
TIME_ZONE = env("GITFORGE_TIMEZONE", "UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_ROOT = BASE_DIR / "uploads"
MEDIA_URL = "media/"

# ---------------------------------------------------------------------------
# كلمات المرور: Argon2id (الافتراضي) + PBKDF2 كخوارزميات ترقية للتوافق
# ---------------------------------------------------------------------------
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# DRF
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.auth.GitTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.GitForgePagination",
    "PAGE_SIZE": 30,
    "DEFAULT_THROTTLE_CLASSES": [
        "apps.core.throttling.RoleBasedThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("GITFORGE_THROTTLE_ANON", "120/hour"),
        "user": env("GITFORGE_THROTTLE_USER", "3600/hour"),
        "auth": "600/minute",
    },
    "EXCEPTION_HANDLER": "apps.core.exceptions.gitforge_exception_handler",
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    # ?format= معامل عمل في نقاط النهاية (أرشيف/تصدير) — لا تجعله اختيار
    # صيغة العرض الخاص بـ DRF وإلا رفض 404 أي قيمة غير zip/json المدعومة
    "URL_FORMAT_OVERRIDE": None,
}

# ---------------------------------------------------------------------------
# إعدادات GitForge الخاصة
# ---------------------------------------------------------------------------
GITFORGE = {
    # أقصى حجم لدفعة push الواحدة عبر HTTP (بايت) — يحمي من استنزاف الموارد
    "MAX_PUSH_SIZE": env_int("GITFORGE_MAX_PUSH_SIZE", 512 * 1024 * 1024),
    # أقصى حجم لملف blob يتم عرضه raw
    "MAX_RAW_SIZE": env_int("GITFORGE_MAX_RAW_SIZE", 10 * 1024 * 1024),
    # حدود تجمع التخزين الافتراضية عند عدم تحديد حد صريح لقاعدة معينة
    # (اختياري: None = بلا حد)
    "DEFAULT_BACKEND_LIMIT_BYTES": env_int("GITFORGE_DEFAULT_BACKEND_LIMIT", 0) or None,
    # سياسة التوزيع عند امتلاء القاعدة الرئيسية للمستودع:
    # spill = توزيع الكائنات الجديدة على باقي القواعد المتاحة
    "SPILL_POLICY": env("GITFORGE_SPILL_POLICY", "spill"),
    # تكرار محاولات الويبهوك وأقصى عدد
    "WEBHOOK_MAX_RETRIES": env_int("GITFORGE_WEBHOOK_MAX_RETRIES", 3),
    "WEBHOOK_TIMEOUT": env_int("GITFORGE_WEBHOOK_TIMEOUT", 10),
    # عدد أيام الاحتفاظ بسجلات التسليم والتدقيق (0 = للأبد)
    "DELIVERY_RETENTION_DAYS": env_int("GITFORGE_DELIVERY_RETENTION_DAYS", 30),
    # تحديد المعدل (نافذة انزلاقية في الذاكرة؛ للإنتاج استخدم Redis)
    "RATE_LIMIT_API_PER_MIN": env_int("GITFORGE_RATE_LIMIT_API_PER_MIN", 600),
    "RATE_LIMIT_GIT_PER_MIN": env_int("GITFORGE_RATE_LIMIT_GIT_PER_MIN", 240),
    "RATE_LIMIT_AUTH_PER_MIN": env_int("GITFORGE_RATE_LIMIT_AUTH_PER_MIN", 20),
    # جلسة المصادقة
    "TOKEN_PREFIX": "gft_",
    "TOKEN_BYTES": 32,
}

# ---------------------------------------------------------------------------
# عناوين النشر (تُستخدم في روابط الاستنساخ والويبهوك)
# ---------------------------------------------------------------------------
GITFORGE_EXTERNAL_URL = env("GITFORGE_EXTERNAL_URL", "http://localhost:8000").rstrip("/")

# ---------------------------------------------------------------------------
# خدمة الواجهة الأمامية (AtherCodeGit) من نفس خادم Django على /app/
# الافتراضي: مجلد AtherCodeGit المجاور للمشروع إن وُجد.
# ---------------------------------------------------------------------------
_frontend = env("GITFORGE_FRONTEND_DIR", "") or str(BASE_DIR.parent / "AtherCodeGit")
GITFORGE_FRONTEND_DIR = _frontend if os.path.isdir(_frontend) else ""

# ---------------------------------------------------------------------------
# تسجيل الأحداث
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "std": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "std"},
    },
    "root": {"handlers": ["console"], "level": env("GITFORGE_LOG_LEVEL", "INFO")},
    "loggers": {
        "dulwich": {"level": "WARNING"},
        "gitforge": {"level": "DEBUG"},
    },
}
