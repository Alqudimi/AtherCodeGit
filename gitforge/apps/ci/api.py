"""REST API لخطوط CI: قائمة، تفاصيل، تشغيل يدوي، سجل المهام."""
from __future__ import annotations

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.ci.models import Job, Pipeline, run_pipeline, trigger_pipeline
from apps.core.permissions import audit
from apps.repos.api import _repo_or_404


def _pipeline_json(p: Pipeline, with_jobs: bool = True) -> dict:
    data = {
        "id": p.pk, "sha": p.sha, "ref": p.ref, "status": p.status,
        "trigger": p.trigger, "created_at": p.created_at,
        "finished_at": p.finished_at, "duration_s": p.duration_s,
    }
    if with_jobs:
        data["jobs"] = [
            {
                "id": j.pk, "name": j.name, "stage": j.stage, "status": j.status,
                "exit_code": j.exit_code, "duration_ms": j.duration_ms,
                "log": j.log[:5000],
            }
            for j in p.jobs.all()
        ]
    return data


@api_view(["GET"])
def pipelines_list(request, owner: str, name: str):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    qs = result.pipelines.all()
    ref = request.query_params.get("ref")
    if ref:
        qs = qs.filter(ref=ref)
    status_q = request.query_params.get("status")
    if status_q:
        qs = qs.filter(status=status_q)
    return Response({"pipelines": [
        _pipeline_json(p, with_jobs=False) for p in qs[:50]
    ]})


@api_view(["GET"])
def pipeline_detail(request, owner: str, name: str, pipeline_id: int):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    pipeline = result.pipelines.filter(pk=pipeline_id).first()
    if pipeline is None:
        return Response({"detail": "الخط غير موجود."}, status=404)
    return Response(_pipeline_json(pipeline))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def pipeline_trigger(request, owner: str, name: str):
    """تشغيل يدوي على شيف/مرجع (يتطلب .gitforge-ci.yml في الشيف)."""
    result = _repo_or_404(owner, name, request.user, write=True)
    if isinstance(result, Response):
        return result
    repo = result
    ref = request.data.get("ref", repo.default_branch)
    from apps.gitengine import browse
    from apps.gitengine.repo import SqlRepo

    try:
        sha = browse.resolve_ref(SqlRepo(repo), ref)
    except KeyError as exc:
        return Response({"detail": str(exc)}, status=400)
    pipeline = trigger_pipeline(repo, sha=sha, ref=ref, trigger="manual")
    if pipeline is None:
        return Response({
            "detail": "لا يوجد .gitforge-ci.yml في هذا الشيف أو لا يحتوي مهاماً.",
        }, status=400)

    import threading

    def work(pid=pipeline.pk):
        from django.db import close_old_connections

        close_old_connections()
        try:
            run_pipeline(Pipeline.objects.get(pk=pid))
        finally:
            close_old_connections()

    threading.Thread(target=work, daemon=True).start()
    audit("ci.trigger", request.user, obj=pipeline, repo=repo.slug, ref=ref)
    return Response(_pipeline_json(pipeline), status=201)


@api_view(["GET"])
def job_log(request, owner: str, name: str, job_id: int):
    result = _repo_or_404(owner, name, request.user)
    if isinstance(result, Response):
        return result
    job = Job.objects.filter(pk=job_id, pipeline__repo=result).first()
    if job is None:
        return Response({"detail": "المهمة غير موجودة."}, status=404)
    return Response({
        "id": job.pk, "name": job.name, "stage": job.stage, "status": job.status,
        "exit_code": job.exit_code, "duration_ms": job.duration_ms, "log": job.log,
    })
