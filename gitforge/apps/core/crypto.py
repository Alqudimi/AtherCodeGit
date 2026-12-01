"""تشفير الأسرار المخزنة في قاعدة التحكم (Fernet/AES-128-CBC + HMAC).

يُستخدم لتشفير DSN قواعد بيانات تجمع التخزين وأسرار الويبهوك قبل حفظها،
بحيث لا تُخزَّن أي بيانات اعتماد بنص صريح.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import os
import stat
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

_PREFIX = b"enc1:"


def _load_or_create_key() -> bytes:
    """مفتاح التشفير: من الإعدادات، وإلا ملف .encryption.key بجانب المشروع."""
    explicit = getattr(settings, "GITFORGE_ENCRYPTION_KEY", "") or ""
    if explicit:
        # نقبل مفتاحاً بصيغة Fernet مباشرة أو أي عبارة نشتق منها مفتاحاً
        try:
            return explicit.encode() if _is_fernet_key(explicit) else _derive(explicit)
        except Exception as exc:  # pragma: no cover
            raise ImproperlyConfigured(f"مفتاح التشفير غير صالح: {exc}") from exc

    key_file = Path(settings.BASE_DIR) / ".encryption.key"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip().encode()
    key = Fernet.generate_key()
    key_file.write_text(key.decode(), encoding="utf-8")
    try:
        os.chmod(key_file, stat.S_IRUSR | stat.S_IWUSR)  # 0600
    except OSError:  # pragma: no cover
        pass
    return key


def _is_fernet_key(value: str) -> bool:
    try:
        raw = base64.urlsafe_b64decode(value.encode())
        return len(raw) == 32
    except (binascii.Error, ValueError):
        return False


def _derive(secret: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())


_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_load_or_create_key())
    return _fernet


def encrypt_text(plain: str) -> str:
    """تشفير نص قبل تخزينه في قاعدة البيانات."""
    if not plain:
        return ""
    token = _get_fernet().encrypt(plain.encode("utf-8"))
    return (_PREFIX + token).decode("ascii")


def decrypt_text(cipher: str) -> str:
    """فك تشفير نص محفوظ. النص غير المشفر يُعاد كما هو (توافقية)."""
    if not cipher:
        return ""
    if not cipher.startswith(_PREFIX.decode()):
        return cipher
    try:
        return _get_fernet().decrypt(cipher[len(_PREFIX):].encode()).decode("utf-8")
    except InvalidToken as exc:
        raise ImproperlyConfigured("فشل فك تشفير سر محفوظ: مفتاح التشفير غير صحيح؟") from exc


def hmac_signature(secret: str, payload: bytes) -> str:
    """توقيع HMAC-SHA256 لإحماء الويبهوك (مثل X-Hub-Signature-256 في GitHub)."""
    import hmac as hmac_mod

    return "sha256=" + hmac_mod.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    import hmac as hmac_mod

    return hmac_mod.compare_digest(a.encode(), b.encode())


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def new_token(settings_dict: dict | None = None) -> str:
    """توليد توكن API عشوائي بادئته gft_."""
    import secrets

    cfg = settings_dict or getattr(settings, "GITFORGE", {})
    prefix = cfg.get("TOKEN_PREFIX", "gft_")
    nbytes = cfg.get("TOKEN_BYTES", 32)
    return prefix + secrets.token_urlsafe(nbytes)
