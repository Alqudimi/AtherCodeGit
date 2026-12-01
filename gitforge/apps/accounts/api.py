"""REST API للحسابات: تسجيل، دخول، ملف شخصي، TOTP، مفاتيح SSH، توكنات، منظمات."""
from __future__ import annotations

import base64

from django.contrib.auth import authenticate, get_user_model
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.generics import ListCreateAPIView, RetrieveDestroyAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import AccessToken, OrgMembership, Organization, SSHKey
from apps.core.permissions import audit

User = get_user_model()


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------
class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id", "username", "email", "display_name", "bio", "location",
            "website", "date_joined", "is_verified", "totp_enabled",
        ]
        read_only_fields = ["id", "date_joined", "is_verified", "totp_enabled"]


class PublicUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "display_name", "bio", "location", "website",
                  "date_joined"]
        read_only_fields = fields


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=10, style={"input_type": "password"})

    class Meta:
        model = User
        fields = ["username", "email", "password", "display_name"]

    def validate_username(self, value: str) -> str:
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("اسم المستخدم محجوز.")
        return value

    def validate_email(self, value: str) -> str:
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("البريد مستخدم مسبقاً.")
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)
    otp = serializers.CharField(required=False, allow_blank=True)


class OrgSerializer(serializers.ModelSerializer):
    role_of_requester = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = ["id", "name", "display_name", "description", "visibility",
                  "created_at", "role_of_requester"]
        read_only_fields = ["id", "created_at"]

    def get_role_of_requester(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            return obj.role_of(user)
        return None


class MemberSerializer(serializers.Serializer):
    username = serializers.CharField()
    role = serializers.ChoiceField(choices=[(v, l) for v, l in [
        ("owner", "مالك"), ("admin", "مشرف"), ("maintainer", "صائن"),
        ("developer", "مطور"), ("reporter", "مُبلِّغ"), ("guest", "ضيف"),
    ]])


class SSHKeySerializer(serializers.ModelSerializer):
    class Meta:
        model = SSHKey
        fields = ["id", "name", "key_type", "key_data", "fingerprint", "created_at"]
        read_only_fields = ["id", "fingerprint", "created_at"]

    def validate_key_data(self, value: str) -> str:
        parts = value.strip().split()
        if len(parts) < 2 or parts[0] not in ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256",
                                              "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521"):
            raise serializers.ValidationError("مفتاح SSH عمومي غير صالح.")
        try:
            raw = base64.b64decode(parts[1] + "===")
        except Exception as exc:
            raise serializers.ValidationError("ترميز المفتاح غير صالح.") from exc
        if len(raw) < 16 or len(raw) > 16384:
            raise serializers.ValidationError("حجم المفتاح غير معقول.")
        fp = SSHKey.fingerprint_of(parts[1])
        if SSHKey.objects.filter(fingerprint=fp).exists():
            raise serializers.ValidationError("المفتاح مسجل مسبقاً.")
        self._key_type = parts[0]
        return value.strip()

    def create(self, validated_data):
        validated_data["key_type"] = self._key_type
        validated_data["fingerprint"] = SSHKey.fingerprint_of(
            validated_data["key_data"].split()[1]
        )
        return super().create(validated_data)


class TokenSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=64)
    scopes = serializers.ListField(child=serializers.CharField(), required=False)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------
class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        audit("user.register", user, ip=request.audit_ip, ua=request.audit_ua)
        return Response(PublicUserSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """إصدار توكن API بعد التحقق من كلمة المرور (+TOTP إن مفعّلة)."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request, username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
            otp=serializer.validated_data.get("otp") or None,
        )
        if user is None:
            audit("user.login_failed", ip=request.audit_ip, ua=request.audit_ua,
                  username=serializer.validated_data["username"])
            return Response({"detail": "بيانات الدخول غير صحيحة."},
                            status=status.HTTP_401_UNAUTHORIZED)
        token_obj, token = AccessToken.issue(user, name=f"login-{timezone.now():%Y%m%d%H%M%S}")
        audit("user.login", user, ip=request.audit_ip, ua=request.audit_ua)
        return Response({"token": token, "user": UserSerializer(user).data})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def put(self, request):
        return self.patch(request)


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        current = request.data.get("current_password", "")
        new = request.data.get("new_password", "")
        if not request.user.check_password(current):
            return Response({"detail": "كلمة المرور الحالية خاطئة."},
                            status=status.HTTP_400_BAD_REQUEST)
        from django.contrib.auth.password_validation import validate_password
        from rest_framework.exceptions import ValidationError as DRFValidationError

        try:
            validate_password(new, request.user)
        except DRFValidationError as exc:
            return Response({"detail": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
        request.user.set_password(new)
        request.user.save(update_fields=["password"])
        audit("user.password_change", request.user, ip=request.audit_ip)
        return Response({"detail": "تم تغيير كلمة المرور."})


class TOTPSetupView(APIView):
    """توليد سر TOTP جديد (لم يُفعّل بعد) مع provisioning URI."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        import pyotp

        secret = pyotp.random_base32()
        request.user.set_totp_secret(secret)
        request.user.save(update_fields=["totp_secret_encrypted"])
        uri = pyotp.totp.TOTP(secret).provisioning_uri(
            name=request.user.email, issuer_name="GitForge"
        )
        return Response({"secret": secret, "provisioning_uri": uri})


class TOTPVerifyView(APIView):
    """تفعيل/تعطيل TOTP بعد التحقق من رمز التطبيق."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        import pyotp

        code = request.data.get("code", "")
        enable = bool(request.data.get("enable", True))
        secret = request.user.get_totp_secret()
        if not secret or not pyotp.TOTP(secret).verify(code, valid_window=1):
            return Response({"detail": "رمز TOTP غير صحيح."},
                            status=status.HTTP_400_BAD_REQUEST)
        request.user.totp_enabled = enable
        request.user.save(update_fields=["totp_enabled"])
        audit("user.totp_" + ("enabled" if enable else "disabled"), request.user,
              ip=request.audit_ip)
        return Response({"detail": "تم التفعيل." if enable else "تم التعطيل.",
                         "totp_enabled": enable})


class SSHKeyListCreateView(ListCreateAPIView):
    serializer_class = SSHKeySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return SSHKey.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        obj = serializer.save(user=self.request.user)
        audit("sshkey.add", self.request.user, obj=obj, ip=self.request.audit_ip)


class SSHKeyDetailView(RetrieveDestroyAPIView):
    serializer_class = SSHKeySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return SSHKey.objects.filter(user=self.request.user)

    def perform_destroy(self, instance):
        audit("sshkey.remove", self.request.user, obj=instance, ip=self.request.audit_ip)
        instance.delete()


class TokenListCreateView(ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        return TokenSerializer

    def get_queryset(self):
        return AccessToken.objects.filter(user=self.request.user, is_active=True)

    def create(self, request, *args, **kwargs):
        serializer = TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        scopes = [s for s in serializer.validated_data.get("scopes", []) if s in
                  dict(AccessToken.SCOPES)]
        obj, token = AccessToken.issue(
            request.user, name=serializer.validated_data["name"],
            scopes=scopes or ["repo", "issues", "pulls"],
            expires_at=serializer.validated_data.get("expires_at"),
        )
        audit("token.create", request.user, obj=obj, ip=request.audit_ip)
        return Response({
            "id": obj.pk, "name": obj.name, "scopes": obj.scopes,
            "token": token,  # يظهر مرة واحدة فقط
        }, status=status.HTTP_201_CREATED)


class TokenDetailView(RetrieveDestroyAPIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return AccessToken.objects.filter(user=self.request.user, is_active=True)

    def retrieve(self, request, *args, **kwargs):
        obj = self.get_object()
        return Response({"id": obj.pk, "name": obj.name, "scopes": obj.scopes,
                         "prefix": obj.token_prefix, "created_at": obj.created_at})

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        audit("token.revoke", self.request.user, obj=instance)


# ---------------------------------------------------------------------------
# المنظمات
# ---------------------------------------------------------------------------
class OrgListCreateView(ListCreateAPIView):
    serializer_class = OrgSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if self.request.user.is_staff:
            return Organization.objects.all()
        return Organization.objects.filter(
            models_Q_filter(self.request.user)
        ).distinct()

    def perform_create(self, serializer):
        org = serializer.save(owner=self.request.user)
        OrgMembership.objects.create(org=org, user=self.request.user, role="owner")
        audit("org.create", self.request.user, obj=org)


def models_Q_filter(user):
    from django.db.models import Q

    return Q(members__user=user)


class OrgDetailView(RetrieveDestroyAPIView):
    serializer_class = OrgSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Organization.objects.all()

    def get_object(self):
        org = Organization.objects.filter(name=self.kwargs["name"]).first()
        if org is None:
            from rest_framework.exceptions import NotFound

            raise NotFound("المنظمة غير موجودة.")
        user = self.request.user
        if org.visibility == "private" and not org.require_role(user, "guest"):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("لا تملك صلاحية رؤية هذه المنظمة.")
        return org

    def destroy(self, request, *args, **kwargs):
        org = self.get_object()
        if not org.require_role(request.user, "owner"):
            return Response({"detail": "المالك فقط يحذف المنظمة."},
                            status=status.HTTP_403_FORBIDDEN)
        audit("org.delete", request.user, obj=org)
        org.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "POST", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def org_members(request, name: str):
    """إدارة أعضاء منظمة."""
    org = Organization.objects.filter(name=name).first()
    if org is None:
        return Response({"detail": "المنظمة غير موجودة."}, status=404)
    role = org.role_of(request.user)
    if role is None and not request.user.is_staff:
        return Response({"detail": "لست عضواً في هذه المنظمة."}, status=403)

    if request.method == "GET":
        members = [{
            "user": PublicUserSerializer(m.user).data,
            "role": m.role, "joined": m.created_at,
        } for m in org.members.select_related("user")]
        return Response({"members": members})

    if request.method == "POST":
        if not org.require_role(request.user, "admin"):
            return Response({"detail": "مطلوب دور مشرف."}, status=403)
        serializer = MemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = User.objects.filter(username=serializer.validated_data["username"]).first()
        if target is None:
            return Response({"detail": "المستخدم غير موجود."}, status=404)
        role_new = serializer.validated_data["role"]
        if role_new == "owner" and not org.require_role(request.user, "owner"):
            return Response({"detail": "المالك فقط يضيف مالكاً."}, status=403)
        membership, created = OrgMembership.objects.update_or_create(
            org=org, user=target, defaults={"role": role_new}
        )
        audit("org.member_add" if created else "org.member_update",
              request.user, obj=membership, org=org.name, role=role_new)
        return Response({"detail": "تمت الإضافة." if created else "تم التحديث."},
                        status=201 if created else 200)

    if request.method == "DELETE":
        username = request.query_params.get("username", "")
        target = User.objects.filter(username=username).first()
        if target is None:
            return Response({"detail": "المستخدم غير موجود."}, status=404)
        if target == org.owner:
            return Response({"detail": "لا يمكن إزالة المالك المؤسس."}, status=400)
        if not org.require_role(request.user, "admin"):
            return Response({"detail": "مطلوب دور مشرف."}, status=403)
        OrgMembership.objects.filter(org=org, user=target).delete()
        audit("org.member_remove", request.user, org=org.name, member=username)
        return Response({"detail": "تمت الإزالة."}, status=200)
    return Response({"detail": "طريقة غير مدعومة."}, status=405)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def whoami_auth(request):
    """فحص التوكن الحالي: هوية ونطاقات."""
    at = getattr(request, "access_token", None)
    return Response({
        "user": request.user.username,
        "auth_method": "token" if at else "session",
        "scopes": at.scopes if at else None,
    })
