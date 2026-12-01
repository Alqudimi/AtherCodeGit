"""مسارات GitForge الرئيسية."""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.static import serve as static_serve

from apps.api.views import api_root

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", api_root, name="api-root"),
    path("api/v1/", include("apps.api.urls")),
    # بروتوكول Git الذكي عبر HTTP: /git/<مالك>/<مستودع>.git/...
    path("git/", include("apps.gitengine.git_urls")),
]

# خدمة الواجهة الأمامية AtherCodeGit من نفس الخادم (نشر بعملية واحدة):
# /app/index.html — تعمل تلقائياً إذا وُجد المجلد عبر GITFORGE_FRONTEND_DIR.
if settings.GITFORGE_FRONTEND_DIR:
    urlpatterns.append(
        path("app/<path:path>", static_serve,
             {"document_root": settings.GITFORGE_FRONTEND_DIR}, name="frontend"),
    )
    urlpatterns.append(
        path("app/", static_serve,
             {"document_root": settings.GITFORGE_FRONTEND_DIR, "path": "index.html"},
             name="frontend-index"),
    )
