"""مستقبلات إشارات الويبهوك: push/repo → dispatch."""
from __future__ import annotations

import logging

from django.utils import timezone

logger = logging.getLogger("gitforge.webhooks")

# مراجع قوية للمستقبلات (إشارات Django ضعيفة المرجع)
_keepalive: list = []


def _register() -> None:
    from apps.gitengine.signals import git_push, repo_created, repo_deleted
    from apps.webhooks.models import dispatch as dispatch_webhook

    def on_push(sender, repo, pusher, updates, commits, **kwargs):
        payload = {
            "event": "push",
            "repo": {"id": repo.pk, "name": repo.name, "full_name": repo.slug},
            "pusher": getattr(pusher, "username", None) or "unknown",
            "ref_updates": [
                {"ref": u["ref"], "old_sha": u["old"], "new_sha": u["new"]}
                for u in updates
            ],
            "commits": commits[:20],
            "timestamp": timezone.now().isoformat(),
        }
        dispatch_webhook(repo, "push", payload)

    def on_repo_created(sender, repo, user, **kwargs):
        dispatch_webhook(repo, "repo", {
            "event": "repo.created",
            "repo": {"id": repo.pk, "name": repo.name, "full_name": repo.slug},
            "actor": getattr(user, "username", None),
            "timestamp": timezone.now().isoformat(),
        })

    def on_repo_deleted(sender, repo, user, name, **kwargs):
        dispatch_webhook(repo, "repo", {
            "event": "repo.deleted",
            "repo": {"id": None, "name": name, "full_name": repo},
            "actor": getattr(user, "username", None),
            "timestamp": timezone.now().isoformat(),
        })

    _keepalive.extend([on_push, on_repo_created, on_repo_deleted])
    git_push.connect(on_push, dispatch_uid="webhooks.on_push")
    repo_created.connect(on_repo_created, dispatch_uid="webhooks.on_repo_created")
    repo_deleted.connect(on_repo_deleted, dispatch_uid="webhooks.on_repo_deleted")
    logger.info("تم تسجيل مستقبلات الويبهوك (%d)", len(_keepalive))
