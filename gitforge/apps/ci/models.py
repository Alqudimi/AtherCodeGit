"""نماذج CI: Pipeline + Job + تشغيل محلي آمن نسبياً (قابل للربط بمشغلات خارجية).

صيغة .gitforge-ci.yml:
    stages: [build, test]
    jobs:
      build:
        stage: build
        commands:
          - echo "بناء"
      unit-tests:
        stage: test
        commands:
          - python -m unittest discover
"""
from __future__ import annotations

import logging

from django.db import models

from apps.core.models import TimeStampedModel
from apps.repos.models import Repository

logger = logging.getLogger("gitforge.ci")

PIPELINE_STATES = [
    ("pending", "بالانتظار"), ("running", "يعمل"), ("success", "ناجح"),
    ("failed", "فاشل"), ("cancelled", "ملغى"),
]
JOB_STATES = [("pending", "بالانتظار"), ("running", "يعمل"), ("success", "ناجح"), ("failed", "فاشل")]


class Pipeline(TimeStampedModel):
    """خط تشغيل مرتبط بشيف commit محدد."""

    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="pipelines")
    sha = models.CharField(max_length=64, db_index=True)
    ref = models.CharField(max_length=256, blank=True)
    status = models.CharField(max_length=12, choices=PIPELINE_STATES, default="pending")
    trigger = models.CharField(max_length=16, default="push")  # push | manual | merge_request
    finished_at = models.DateTimeField(null=True, blank=True)
    message = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "خط CI"
        verbose_name_plural = "خطوط CI"

    @property
    def duration_s(self) -> int | None:
        if self.finished_at is None:
            return None
        return int((self.finished_at - self.created_at).total_seconds())

    def __str__(self) -> str:
        return f"pipeline#{self.pk}@{self.sha[:8]}"


class Job(TimeStampedModel):
    """مهمة داخل خط: اسم + مرحلة + أوامر + مخرجات."""

    pipeline = models.ForeignKey(Pipeline, on_delete=models.CASCADE, related_name="jobs")
    name = models.CharField(max_length=120)
    stage = models.CharField(max_length=60, default="test")
    commands = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=JOB_STATES, default="pending")
    exit_code = models.IntegerField(null=True, blank=True)
    log = models.TextField(blank=True, editable=False)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]
        verbose_name = "مهمة CI"
        verbose_name_plural = "مهام CI"

    def __str__(self) -> str:
        return f"{self.name} ({self.status})"


def parse_ci_yaml(content: str) -> dict | None:
    """تحليل .gitforge-ci.yml → {'stages': [...], 'jobs': [...]} أو None."""
    try:
        import yaml
    except ImportError:  # pragma: no cover
        return None
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    stages = data.get("stages") or []
    jobs = []
    for name, spec in (data.get("jobs") or {}).items():
        if not isinstance(spec, dict):
            continue
        jobs.append({
            "name": str(name)[:120],
            "stage": str(spec.get("stage", stages[0] if stages else "test"))[:60],
            "commands": [str(c) for c in (spec.get("commands") or [])][:20],
            "timeout_s": min(int(spec.get("timeout", 600)), 3600),
        })
    return {"stages": [str(s) for s in stages][:10], "jobs": jobs}


def trigger_pipeline(repo: Repository, sha: str, ref: str, trigger: str = "push") -> Pipeline | None:
    """ابنِ خطاً جديداً إذا وُجد ملف CI في الشيف؛ يعيد Pipeline أو None."""
    from apps.gitengine.browse import read_blob
    from apps.gitengine.repo import SqlRepo

    try:
        sqlrepo = SqlRepo(repo)
        blob = read_blob(sqlrepo, sha, ".gitforge-ci.yml")
    except Exception:
        try:
            blob = read_blob(sqlrepo, sha, ".gitforge-ci.yaml")
        except Exception:
            return None
    spec = parse_ci_yaml(blob["content"].decode("utf-8", "replace"))
    if not spec or not spec["jobs"]:
        return None
    pipeline = Pipeline.objects.create(repo=repo, sha=sha, ref=ref, status="pending",
                                       trigger=trigger)
    for j in spec["jobs"]:
        Job.objects.create(pipeline=pipeline, name=j["name"], stage=j["stage"],
                           commands=j["commands"])
    return pipeline


def run_pipeline(pipeline: Pipeline) -> None:
    """تشغيل خط داخل مجلد مؤقت: export الشجرة عبر dulwich ثم تنفيذ الأوامر."""
    import os
    import subprocess
    import tempfile
    from pathlib import Path

    from django.utils import timezone

    from apps.gitengine.repo import SqlRepo

    pipeline.status = "running"
    pipeline.save(update_fields=["status"])
    sqlrepo = SqlRepo(pipeline.repo)
    ok_all = True
    for job in pipeline.jobs.all():
        job.status = "running"
        job.save(update_fields=["status"])
        started = timezone.now()
        logs = []
        code = 0
        workdir = None
        try:
            workdir = tempfile.mkdtemp(prefix="gitforge-ci-")
            _export_tree(sqlrepo, pipeline.sha, Path(workdir))
            for cmd in job.commands:
                result = subprocess.run(
                    cmd, shell=True, cwd=workdir,
                    capture_output=True, timeout=3600,
                    env={**os.environ, "GITFORGE_CI": "1", "GITFORGE_SHA": pipeline.sha,
                         "GITFORGE_REF": pipeline.ref},
                )
                logs.append(f"$ {cmd}\n{result.stdout.decode('utf-8', 'replace')}"
                            f"{result.stderr.decode('utf-8', 'replace')}")
                if result.returncode != 0:
                    code = result.returncode
                    logs.append(f"فشل الأمر برمز {code}")
                    break
        except subprocess.TimeoutExpired:
            code = 124
            logs.append("انتهت المهلة")
        except Exception as exc:  # pragma: no cover
            code = 1
            logs.append(f"خطأ مشغل: {exc}")
        finally:
            import shutil

            if workdir:
                shutil.rmtree(workdir, ignore_errors=True)
        job.exit_code = code
        job.log = "\n".join(logs)[:100_000]
        job.status = "success" if code == 0 else "failed"
        job.duration_ms = int((timezone.now() - started).total_seconds() * 1000)
        job.save(update_fields=["exit_code", "log", "status", "duration_ms"])
        if code != 0:
            ok_all = False
            break
    pipeline.status = "success" if ok_all else "failed"
    pipeline.finished_at = timezone.now()
    pipeline.save(update_fields=["status", "finished_at"])


def _export_tree(sqlrepo, sha: str, dest: Path) -> None:
    """تفريغ شجرة الشيف إلى مجلد (بدون .git) لتشغيل الأوامر."""
    from dulwich.objects import Blob, Tree

    commit = sqlrepo.object_store[sha.encode()]
    tree = sqlrepo.object_store[commit.tree]

    def walk(t: Tree, base: Path) -> None:
        for entry in t.items():
            name = entry.path.decode("utf-8", "replace")
            # أمان: ارفض المسارات الهاربة
            if ".." in name.split("/") or name.startswith("/"):
                continue
            obj = sqlrepo.object_store[entry.sha]
            if isinstance(obj, Tree):
                sub = base / name
                sub.mkdir(parents=True, exist_ok=True)
                walk(obj, sub)
            elif isinstance(obj, Blob):
                p = base / name
                p.write_bytes(obj.data)
                if entry.mode & 0o111:
                    try:
                        p.chmod(0o755)
                    except OSError:
                        pass

    walk(tree, dest)
