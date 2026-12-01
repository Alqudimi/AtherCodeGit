"""خلفية مصادقة مع دعم TOTP (المصادقة الثنائية)."""
from __future__ import annotations

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model

User = get_user_model()


class TOTPModelBackend(ModelBackend):
    """نفس ModelBackend لكن يتحقق من رمز TOTP عند تفعيل المصادقة الثنائية.

    إرسال الرمز: تمرير kwarg `otp=` إلى authenticate() أو رأس X-GitForge-OTP.
    """

    def authenticate(self, request, username=None, password=None, otp=None, **kwargs):
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is None:
            return None
        if user.totp_enabled:
            import pyotp

            secret = user.get_totp_secret()
            if not secret or not otp or not pyotp.TOTP(secret).verify(otp.strip(), valid_window=1):
                return None
        return user
