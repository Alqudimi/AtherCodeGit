"""نقطة جذر API: فهرس نقاط النهاية + إحصاءات عامة."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def api_root(request):
    base = "/api/v1/"
    return Response({
        "name": "GitForge API",
        "version": "v1",
        "description": "نواة خادم استضافة Git مشابه لـ GitHub/GitLab فوق قواعد SQL",
        "endpoints": {
            "auth": {
                "register": base + "users/register",
                "login": base + "users/login",
                "me": base + "user",
                "tokens": base + "user/tokens",
                "ssh_keys": base + "user/ssh-keys",
                "totp_setup": base + "user/totp/setup",
            },
            "orgs": base + "orgs",
            "repos": base + "repos",
            "repo": base + "repos/<owner>/<repo>",
            "repo_git": base + "repos/<owner>/<repo>/commits|branches|tags|tree|content|compare",
            "issues": base + "repos/<owner>/<repo>/issues",
            "pull_requests": base + "repos/<owner>/<repo>/pulls",
            "webhooks": base + "repos/<owner>/<repo>/webhooks",
            "ci": base + "repos/<owner>/<repo>/pipelines",
            "storage_pool": base + "storage/pool",
            "search": base + "search?q=",
            "git_http": "/git/<owner>/<repo>.git/info/refs",
        },
        "stats": {
            "repositories": _count_repos(),
            "users": _count_users(),
        },
    })


def _count_repos() -> int:
    from apps.repos.models import Repository

    return Repository.objects.filter(is_active=True).count()


def _count_users() -> int:
    from django.contrib.auth import get_user_model

    return get_user_model().objects.count()
