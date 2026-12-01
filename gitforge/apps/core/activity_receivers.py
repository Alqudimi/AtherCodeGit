"""مستقبل النشاط العام: يسجل أحداث الدفع والإنشاء في ActivityEvent."""
from __future__ import annotations

import logging

logger = logging.getLogger("gitforge.activity")

# مراجع قوية للمستقبلات: إشارات Django تخزن مراجع ضعيفة، وبغير هذا
# يجمع جامع البيانات المهملات الدوال المتداخلة بعد انتهاء ready()
_keepalive: list = []


def _register() -> None:
    from apps.gitengine.signals import git_push, repo_created, repo_deleted

    def on_push(sender, repo, pusher, updates, commits, **kwargs):
        from apps.core.models import ActivityEvent

        ActivityEvent.objects.create(
            actor=pusher if getattr(pusher, "is_authenticated", False) else None,
            event="push", repository=repo,
            payload={
                "refs": [u["ref"] for u in updates],
                "commits_count": len(commits),
                "commits": commits[:10],
            },
        )

    def on_repo_created(sender, repo, user, **kwargs):
        from apps.core.models import ActivityEvent

        ActivityEvent.objects.create(
            actor=user if getattr(user, "is_authenticated", False) else None,
            event="create_repo", repository=repo,
            org=repo.owner_org, payload={"name": repo.name},
        )

    def on_repo_deleted(sender, repo, user, name, **kwargs):
        from apps.core.models import ActivityEvent

        ActivityEvent.objects.create(
            actor=user if getattr(user, "is_authenticated", False) else None,
            event="delete_repo",
            org=repo.owner_org if repo else None,
            payload={"name": name},
        )

    receivers = [on_push, on_repo_created, on_repo_deleted]
    _keepalive.extend(receivers)
    git_push.connect(on_push, dispatch_uid="activity.on_push")
    repo_created.connect(on_repo_created, dispatch_uid="activity.on_repo_created")
    repo_deleted.connect(on_repo_deleted, dispatch_uid="activity.on_repo_deleted")
    logger.info("تم تسجيل مستقبلات النشاط العام (%d)", len(_keepalive))
