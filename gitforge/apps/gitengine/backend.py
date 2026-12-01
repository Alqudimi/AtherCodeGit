"""Backend لـ Dulwich: يفتح مستودعاً SQL بدل نظام الملفات."""
from __future__ import annotations

from dulwich.server import Backend

from apps.gitengine.repo import SqlRepo


class GitForgeBackend(Backend):
    """Backend مرتبط بمستودع Django محدد (يستقبل المسار ويتجاهله)."""

    def __init__(self, dj_repo):
        self.dj_repo = dj_repo

    def open_repository(self, path) -> SqlRepo:  # noqa: ARG002
        return SqlRepo(self.dj_repo)
