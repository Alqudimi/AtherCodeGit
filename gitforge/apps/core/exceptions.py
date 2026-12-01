"""معالجة أخطاء موحدة + فئات استثناءات GitForge."""
from rest_framework.views import exception_handler


class GitForgeError(Exception):
    """خطأ عمل عام في GitForge."""


class StoragePoolFullError(GitForgeError):
    """امتلاء تجمع التخزين بالكامل."""


class BackendQuotaExceededError(GitForgeError):
    """تجاوز حصة قاعدة بيانات معينة."""


class PermissionDeniedError(GitForgeError):
    pass


def gitforge_exception_handler(exc, context):
    """يعيد أخطاء GitForge بصيغة JSON موحدة."""
    from rest_framework.response import Response

    response = exception_handler(exc, context)
    if response is not None:
        return response
    if isinstance(exc, GitForgeError):
        status = 507 if isinstance(exc, StoragePoolFullError) else 400
        return Response({"detail": str(exc)}, status=status)
    return None
