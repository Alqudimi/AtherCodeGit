"""استقبالات طلبات الدمج: مزامنة رأس الفرع المصدر عند الدفع.

عند دفع أي فرع يُحدَّث head_sha لكل طلبات الدمج المفتوحة التي مصدرها
هذا الفرع — يبقى الشيف المرجعي دقيقاً لتعليقات المراجعة (كشف «قديمة»).
"""
from __future__ import annotations

import logging

from apps.gitengine.signals import git_push

logger = logging.getLogger("gitforge.pulls")


def on_push(sender, repo, updates, **kwargs):
    from apps.pulls.models import PullRequest

    touched = 0
    for u in updates or []:
        ref = u.get("ref") or ""
        new = u.get("new")
        if not new or not ref.startswith("refs/heads/"):
            continue
        branch = ref[len("refs/heads/"):]
        touched += PullRequest.objects.filter(
            repo=repo, state="open", source_branch=branch,
        ).exclude(head_sha=new).update(head_sha=new)
    if touched:
        logger.info("حدّثت رأس %d طلب دمج في %s بعد الدفع", touched, repo.slug)


def connect() -> None:
    git_push.connect(on_push, dispatch_uid="pulls.on_push")
