"""系统、任务与档案域能力（CAP-SYS-01~03、CAP-JOB-01~03、CAP-ARC-01~04）。"""

from __future__ import annotations

import platform
import socket
import sys
from dataclasses import replace
from pathlib import Path

from pydantic import BaseModel, Field

from molbench import __version__
from molbench.capabilities.base import CapContext
from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import CapabilitySpec


# ---------------------------------------------------------------- 模型
class Empty(BaseModel):
    pass


class CheckOut(BaseModel):
    ok: bool
    checks: dict[str, str]
    warnings: list[str]


class CacheClearReq(BaseModel):
    scope: str = "cache"


class CacheClearOut(BaseModel):
    freed_mb: float
    scope: str


class VersionOut(BaseModel):
    app: str
    schema_version: int
    python: str
    metrics: dict[str, str]
    capabilities: int


class ProjectReq(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""


class ProjectOut(BaseModel):
    project_id: int
    name: str


class ProjectListOut(BaseModel):
    projects: list[ProjectOut]


class DeleteProjectReq(BaseModel):
    project_id: int


class DeleteProjectOut(BaseModel):
    deleted: bool
    files_removed: int


class ListRunsReq(BaseModel):
    project_id: int
    limit: int = 50


class RunItem(BaseModel):
    run_id: int
    model_label: str
    status: str
    dataset_id: int
    started_at: str | None = None
    duration_ms: int = 0


class RunsOut(BaseModel):
    runs: list[RunItem]


class JobSubmitReq(BaseModel):
    cap_id: str
    payload: dict = Field(default_factory=dict)
    kind: str = "metrics"


class JobSubmitOut(BaseModel):
    job_id: str


class JobStatusReq(BaseModel):
    job_id: str


class JobStatusOut(BaseModel):
    job_id: str
    status: str
    progress: float
    stage: str
    message: str = ""


class JobCancelOut(BaseModel):
    cancelled: bool


# ---------------------------------------------------------------- 能力
class EnvironmentCheck:
    SPEC = CapabilitySpec(
        id="CAP-SYS-01", name="环境自检", version="1.0.0",
        input_model=Empty, output_model=CheckOut,
        side_effects="file", idempotent=True, test_ids=("TC-SYS-01-A",),
    )

    def run(self, req: Empty, ctx: CapContext) -> CheckOut:
        checks: dict[str, str] = {}
        warnings: list[str] = []
        checks["python"] = platform.python_version()
        try:
            import rdkit

            checks["rdkit"] = getattr(rdkit, "__version__", "unknown")
        except Exception:  # noqa: BLE001
            checks["rdkit"] = "MISSING"
            warnings.append("RDKit 不可用")
        try:
            import dash

            checks["dash"] = dash.__version__
        except Exception:  # noqa: BLE001
            checks["dash"] = "MISSING"
        try:
            import torch  # noqa: F401

            checks["torch"] = "installed"
        except Exception:  # noqa: BLE001
            checks["torch"] = "optional-missing"

        weights = ctx.settings.weights_path
        checks["chemnet"] = "found" if weights and Path(weights).exists() else "missing"
        if checks["chemnet"] == "missing":
            warnings.append("未找到 ChemNet 权重，FCD 不可用")

        home = Path(ctx.settings.home)
        try:
            home.mkdir(parents=True, exist_ok=True)
            probe = home / ".probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            checks["dirs"] = "writable"
        except OSError:
            checks["dirs"] = "not-writable"
            warnings.append(f"目录不可写：{home}")

        low, high = ctx.settings.port_range
        free_port = ""
        for port in range(low, high + 1):
            with socket.socket() as sock:
                try:
                    sock.bind(("127.0.0.1", port))
                    free_port = str(port)
                    break
                except OSError:
                    continue
        checks["port"] = free_port or "none"
        if not free_port:
            warnings.append("端口段全部被占用")

        try:
            from matplotlib import font_manager

            font_manager.findfont("Microsoft YaHei", fallback_to_default=False)
            checks["cjk_font"] = "found"
        except Exception:  # noqa: BLE001
            checks["cjk_font"] = "missing"
            warnings.append("未找到中文字体，图表可能显示方块")

        ok = checks.get("rdkit") not in (None, "MISSING") and checks["dirs"] == "writable"
        return CheckOut(ok=ok, checks=checks, warnings=warnings)


class CacheClear:
    SPEC = CapabilitySpec(
        id="CAP-SYS-02", name="缓存清理", version="1.0.0",
        input_model=CacheClearReq, output_model=CacheClearOut,
        side_effects="cache", idempotent=False, test_ids=("TC-SYS-02-A",),
    )

    def run(self, req: CacheClearReq, ctx: CapContext) -> CacheClearOut:
        before = ctx.cache.stats().size_bytes if hasattr(ctx.cache.stats(), "size_bytes") else 0
        removed = ctx.cache.clear()
        after = ctx.cache.stats().size_bytes if hasattr(ctx.cache.stats(), "size_bytes") else 0
        freed = max(0.0, (before - after) / (1024 * 1024))
        _ = removed
        return CacheClearOut(freed_mb=round(freed, 2), scope=req.scope)


class VersionInfo:
    SPEC = CapabilitySpec(
        id="CAP-SYS-03", name="版本信息", version="1.0.0",
        input_model=Empty, output_model=VersionOut,
        side_effects="none", idempotent=True, test_ids=("TC-SYS-03-A",),
    )

    def run(self, req: Empty, ctx: CapContext) -> VersionOut:
        from molbench import SCHEMA_VERSION

        specs = ctx.metrics.specs()
        return VersionOut(
            app=__version__,
            schema_version=SCHEMA_VERSION,
            python=sys.version.split()[0],
            metrics={s.key: s.version for s in specs},
            capabilities=len(getattr(ctx, "caps", {}).ids()) if getattr(ctx, "caps", None) else 0,
        )


class CreateProject:
    SPEC = CapabilitySpec(
        id="CAP-ARC-01", name="建项目", version="1.0.0",
        input_model=ProjectReq, output_model=ProjectOut,
        side_effects="db", idempotent=False, test_ids=("TC-ARC-01-A",),
    )

    def run(self, req: ProjectReq, ctx: CapContext) -> ProjectOut:
        pid = ctx.store.create_project(req.name, req.description)
        return ProjectOut(project_id=pid, name=req.name)


class ListProjects:
    SPEC = CapabilitySpec(
        id="CAP-ARC-02", name="列项目", version="1.0.0",
        input_model=Empty, output_model=ProjectListOut,
        side_effects="none", idempotent=True, test_ids=("TC-ARC-02-A",),
    )

    def run(self, req: Empty, ctx: CapContext) -> ProjectListOut:
        return ProjectListOut(
            projects=[ProjectOut(project_id=int(p.project_id), name=str(p.name))
                      for p in ctx.store.list_projects()]
        )


class ListRuns:
    SPEC = CapabilitySpec(
        id="CAP-ARC-04", name="列批次", version="1.0.0",
        input_model=ListRunsReq, output_model=RunsOut,
        side_effects="none", idempotent=True, test_ids=("TC-ARC-04-A",),
    )

    def run(self, req: ListRunsReq, ctx: CapContext) -> RunsOut:
        rows = ctx.store.list_runs(req.project_id, limit=req.limit)
        return RunsOut(
            runs=[
                RunItem(
                    run_id=int(r.run_id), model_label=str(r.model_label),
                    status=str(r.status), dataset_id=int(r.dataset_id),
                    started_at=getattr(r, "started_at", None),
                    duration_ms=int(getattr(r, "duration_ms", 0) or 0),
                )
                for r in rows
            ]
        )


class DeleteProject:
    SPEC = CapabilitySpec(
        id="CAP-ARC-03", name="删除项目", version="1.0.0",
        input_model=DeleteProjectReq, output_model=DeleteProjectOut,
        error_codes=(str(ErrorCode.PROJECT_NOT_FOUND),),
        side_effects="db", idempotent=False, test_ids=("TC-ARC-03-A",),
    )

    def run(self, req: DeleteProjectReq, ctx: CapContext) -> DeleteProjectOut:
        if ctx.store.get_project(req.project_id) is None:
            raise MBError(ErrorCode.PROJECT_NOT_FOUND, f"项目不存在：{req.project_id}")
        reports = ctx.store.list_reports(req.project_id)
        removed = 0
        for item in reports:
            path = Path(str(item.path))
            if path.exists() and path.is_file():
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
        ctx.store.delete_project(req.project_id)
        return DeleteProjectOut(deleted=True, files_removed=removed)


class SubmitJob:
    SPEC = CapabilitySpec(
        id="CAP-JOB-01", name="提交任务", version="1.0.0",
        input_model=JobSubmitReq, output_model=JobSubmitOut,
        side_effects="db", idempotent=False, test_ids=("TC-JOB-01-A",),
    )

    def run(self, req: JobSubmitReq, ctx: CapContext) -> JobSubmitOut:
        caps = getattr(ctx, "caps", None)
        if caps is None:
            raise MBError(ErrorCode.CONTRACT_VIOLATION, "能力注册表不可用")

        def _fn(job_ctx) -> dict:
            inner = replace(ctx, progress=job_ctx.progress, cancel=job_ctx)
            return caps.invoke(req.cap_id, req.payload, inner)

        job_id = ctx.jobs.submit(req.kind, _fn, {"cap_id": req.cap_id})
        return JobSubmitOut(job_id=job_id)


class JobStatus:
    SPEC = CapabilitySpec(
        id="CAP-JOB-02", name="查询进度", version="1.0.0",
        input_model=JobStatusReq, output_model=JobStatusOut,
        error_codes=(str(ErrorCode.JOB_NOT_FOUND),),
        side_effects="none", idempotent=True, test_ids=("TC-JOB-02-A",),
    )

    def run(self, req: JobStatusReq, ctx: CapContext) -> JobStatusOut:
        snap = ctx.jobs.status(req.job_id)
        return JobStatusOut(
            job_id=getattr(snap, "id", req.job_id), status=snap.status,
            progress=float(snap.progress),
            stage=getattr(snap, "stage", "") or "", message=getattr(snap, "message", "") or "",
        )


class JobCancel:
    SPEC = CapabilitySpec(
        id="CAP-JOB-03", name="取消任务", version="1.0.0",
        input_model=JobStatusReq, output_model=JobCancelOut,
        side_effects="db", idempotent=False, test_ids=("TC-JOB-03-A",),
    )

    def run(self, req: JobStatusReq, ctx: CapContext) -> JobCancelOut:
        return JobCancelOut(cancelled=bool(ctx.jobs.cancel(req.job_id)))
