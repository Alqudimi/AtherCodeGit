"""مسارات بروتوكول Git الذكي."""
from django.urls import re_path

from apps.gitengine import views

urlpatterns = [
    re_path(
        r"^(?P<owner>[A-Za-z0-9][A-Za-z0-9_.-]*)/(?P<repo_name>[^/]+?)\.git/info/refs$",
        views.info_refs, name="git-info-refs",
    ),
    re_path(
        r"^(?P<owner>[A-Za-z0-9][A-Za-z0-9_.-]*)/(?P<repo_name>[^/]+?)\.git/"
        r"(?P<service>git-upload-pack|git-receive-pack)$",
        views.service_rpc, name="git-service",
    ),
]
