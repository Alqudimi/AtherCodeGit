"""مستقبل إشارة الدفع → تشغيل خط CI تلقائياً."""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger("gitforge.ci")

# مراجع قوية للمستقبل (إشارات Django ضعيفة المرجع)
_keepalive: list = []


def _register() -> None:
    from apps.gitengine.signals import git_push

    def on_push(sender, repo, pusher, updates, commits, **kwargs):
        """ابنِ خطاً لكل فرع محدث (إن وُجد .gitforge-ci.yml في الشيف الجديد)."""
        from django.db import close_old_connections

        from apps.ci.models import Pipeline, run_pipeline, trigger_pipeline

        for update in updates:
            if not update.get("new") or update["ref"] == "HEAD":
                continue
            try:
                close_old_connections()
                pipeline = trigger_pipeline(
                    repo, sha=update["new"], ref=update["ref"], trigger="push"
                )
            except Exception as exc:  # pragma: no cover
                logger.warning("تعذر إنشاء خط CI لـ %s: %s", repo.slug, exc)
                continue
            if pipeline is None:
                continue

            def work(pid=pipeline.pk):
                from django.db import close_old_connections as _c

                _c()
                try:
                    run_pipeline(Pipeline.objects.get(pk=pid))
                except Exception:  # pragma: no cover
                    logger.exception("فشل تشغيل الخط %d", pid)
                finally:
                    _c()

            threading.Thread(target=work, daemon=True).start()

    _keepalive.append(on_push)
    git_push.connect(on_push, dispatch_uid="ci.on_push")
    logger.info("تم تسجيل مستقبل CI (%d)", len(_keepalive))
