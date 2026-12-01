"""مستقبلات فهرس البحث: تفهرس تلقائياً عند إنشاء/تعديل الكائنات وعند الدفع."""
from __future__ import annotations

import logging

logger = logging.getLogger("gitforge.search")

_keepalive: list = []


def _register() -> None:
    from django.db.models.signals import post_delete, post_save
    from django.dispatch import receiver

    from apps.core import search_index
    from apps.gitengine.signals import git_push, repo_deleted
    from apps.issues.models import Issue
    from apps.pulls.models import PullRequest
    from apps.repos.models import Repository

    def _on_repo_saved(sender, instance: Repository, **kwargs):
        try:
            search_index.index_repo(instance)
        except Exception as exc:  # الفهرسة لا تكسر العمليات الأساسية أبداً
            logger.warning("تعذر فهرسة المستودع %s: %s", instance.slug, exc)

    def _on_repo_deleted(sender, instance, **kwargs):
        try:
            search_index.deindex_repo(instance)
        except Exception as exc:
            logger.warning("تعذر إزالة فهرسة المستودع: %s", exc)

    def _on_issue_saved(sender, instance: Issue, **kwargs):
        try:
            search_index.index_issue(instance)
        except Exception as exc:
            logger.warning("تعذر فهرسة المشكلة #%s: %s", instance.number, exc)

    def _on_pr_saved(sender, instance: PullRequest, **kwargs):
        try:
            search_index.index_pr(instance)
        except Exception as exc:
            logger.warning("تعذر فهرسة طلب الدمج #%s: %s", instance.number, exc)

    def _on_push(sender, repo, **kwargs):
        # الدفع قد يغيّر README → أعد فهرسة وثيقة المستودع وREADME
        try:
            search_index.index_repo(repo)
        except Exception as exc:
            logger.warning("تعذر إعادة فهرسة %s بعد الدفع: %s", repo.slug, exc)

    def _on_repo_hard_delete(sender, instance, **kwargs):
        try:
            search_index.deindex_repo(instance)
        except Exception:
            pass

    receivers = [
        (_on_repo_saved, "search.on_repo_saved"),
        (_on_repo_deleted, "search.on_repo_deleted"),
        (_on_issue_saved, "search.on_issue_saved"),
        (_on_pr_saved, "search.on_pr_saved"),
        (_on_push, "search.on_push"),
    ]
    post_save.connect(_on_repo_saved, sender=Repository,
                      dispatch_uid="search.on_repo_saved")
    post_delete.connect(_on_repo_deleted, sender=Repository,
                        dispatch_uid="search.on_repo_deleted")
    post_save.connect(_on_issue_saved, sender=Issue,
                      dispatch_uid="search.on_issue_saved")
    post_save.connect(_on_pr_saved, sender=PullRequest,
                      dispatch_uid="search.on_pr_saved")
    git_push.connect(_on_push, dispatch_uid="search.on_push")
    repo_deleted.connect(_on_repo_hard_delete, dispatch_uid="search.on_repo_signal_delete")
    _keepalive.extend([r[0] for r in receivers])
    logger.info("تم تسجيل مستقبلات فهرس البحث (%d)", len(_keepalive))
