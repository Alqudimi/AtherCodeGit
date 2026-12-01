"""مصادقة GitForge: توكنات DRF + أساس HTTP للمستخدم المباشر (git client)."""
from __future__ import annotations

import base64
import binascii

from django.contrib.auth import authenticate, get_user_model
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

User = get_user_model()


class GitTokenAuthentication(BaseAuthentication):
    """مصادقة التوكن: الترويسة Authorization: Bearer gft_xxx (أو Token gft_xxx)."""

    keyword = [b"bearer", b"token"]

    def authenticate(self, request):
        auth = get_authorization_header(request).split()
        if not auth:
            return None
        if auth[0].lower() not in self.keyword:
            return None
        if len(auth) != 2:
            raise AuthenticationFailed("صيغة توكن غير صالحة: Bearer <token>")
        token = auth[1].decode()
        user, at = self._lookup_token(token)
        if user is None:
            raise AuthenticationFailed("توكن غير صالح أو منتهي")
        request.access_token = at
        return (user, at)

    def authenticate_header(self, request):
        return 'Bearer realm="gitforge"'

    @staticmethod
    def _lookup_token(token: str):
        from apps.core.crypto import sha256_hex
        from apps.accounts.models import AccessToken

        at = AccessToken.objects.select_related("user").filter(
            token_hash=sha256_hex(token.encode()), is_active=True
        ).first()
        if at is None:
            return None, None
        if at.expires_at and at.expires_at < timezone.now():
            return None, None
        # تحديث آخر استخدام (رخيص)
        AccessToken.objects.filter(pk=at.pk).update(last_used_at=timezone.now())
        return at.user, at


def basic_authenticate(request):
    """مصادقة HTTP Basic لعميل git.

    يقبل: username:password أو username:<توكن> — تُستخدم في مسارات /git/.
    تعيد (user, auth_method) أو None.
    """
    auth = get_authorization_header(request).split()
    if not auth or auth[0].lower() != b"basic":
        return None
    if len(auth) != 2:
        return None
    try:
        decoded = base64.b64decode(auth[1]).decode("utf-8")
        username, _, secret = decoded.partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return None
    if not username or not secret:
        return None

    # 1) توكن شخصي
    user, at = GitTokenAuthentication._lookup_token(secret)
    if user is not None:
        return user, "token"

    # 2) كلمة مرور (مع TOTP اختياري عبر رأس X-GitForge-OTP)
    otp = request.headers.get("X-GitForge-OTP", "")
    user_obj = User.objects.filter(username=username).first()
    if user_obj is None:
        # تجربة جلفة زمنية ثابتة لمنع حصر أسماء المستخدمين (timing/user enum)
        authenticate(username="__nobody__", password="__nothing__")
        return None, None
    user = authenticate(request=request, username=username, password=secret,
                        otp=otp or None)
    return (user, "password") if user else (None, None)
