"""jobs.py —— 后台任务池、进度与取消。

职责：计算池 2 线程 / IO 池 1 线程、任务状态机、进度节流落库、协作式取消。
依赖：标准库 concurrent.futures/threading/uuid；molbench.core.errors；services.store。
章节：02 §4.1、04 §6.9（进度阈值 2%）与 TC-JOB-01/03。
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, get_args

from molbench.core.errors import ErrorCode, MBError
from molbench.services.store import Store

logger = logging.getLogger(__name__)

JobKind = Literal["import", "metrics", "embed", "report", "export"]
JobStatus = Literal[
    "pending",
    "running",
    "done",
    "done_with_errors",
    "failed",
    "cancelled",
]

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {"done", "done_with_errors", "failed", "cancelled"}
)
_KINDS: frozenset[str] = frozenset(get_args(JobKind))
_IO_KINDS: frozenset[str] = frozenset({"import", "report", "export"})
_ALLOWED: dict[str, frozenset[str]] = {
    "pending": frozenset({"running", "cancelled", "failed"}),
    "running": frozenset({"done", "done_with_errors", "failed", "cancelled"}),
    "done": frozenset(),
    "done_with_errors": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


def _now() -> datetime:
    """返回带时区的当前时间。"""
    return datetime.now().astimezone()


@dataclass(slots=True)
class Job:
    """任务的内存态；``cancel_flag`` 供计算循环轮询。"""

    id: str
    kind: JobKind
    status: JobStatus = "pending"
    progress: float = 0.0
    stage: str = ""
    message: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_now)
    finished_at: datetime | None = None
    duration_ms: int = 0
    cancel_flag: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True, slots=True)
class JobSnapshot:
    """任务状态的一致快照，可安全跨线程读取与落库。"""

    id: str
    kind: str
    status: str
    progress: float
    stage: str
    message: str
    payload: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None
    duration_ms: int


JobFn = Callable[["JobContext"], Any]


class JobContext:
    """传给任务函数的上下文。

    Args:
        job: 任务内存态。
        reporter: 进度上报器。
    """

    def __init__(self, job: Job, reporter: _ProgressReporter) -> None:
        self._job = job
        self._reporter = reporter

    @property
    def job_id(self) -> str:
        """任务 id。"""
        return self._job.id

    def progress(self, stage: str, frac: float) -> None:
        """上报进度，内部按 2% 阈值合并写库。

        Args:
            stage: 阶段描述。
            frac: 0..1 的完成比例。
        """
        self._reporter(stage, frac)

    def cancel(self) -> bool:
        """检查是否已请求取消（任务循环中轮询）。"""
        return self._job.cancel_flag.is_set()

    def raise_if_cancelled(self) -> None:
        """若已请求取消则抛出 MB-3001。

        Raises:
            MBError: 任务已取消。
        """
        if self.cancel():
            raise MBError(ErrorCode.JOB_CANCELLED, "任务已取消")


class _ProgressReporter:
    """把进度写入内存态，并在变化达到阈值时落库。"""

    def __init__(
        self,
        job: Job,
        lock: threading.RLock,
        persist: Callable[[Job], None],
        threshold: float = 0.02,
    ) -> None:
        self._job = job
        self._lock = lock
        self._persist = persist
        self._threshold = threshold
        self._last_written = 0.0

    def __call__(self, stage: str, frac: float) -> None:
        value = min(max(float(frac), 0.0), 1.0)
        with self._lock:
            changed_stage = bool(stage) and stage != self._job.stage
            if stage:
                self._job.stage = stage
            if value > self._job.progress:
                self._job.progress = value
            current = self._job.progress
            reached_end = current >= 1.0 and self._last_written < 1.0
            should_write = (
                changed_stage
                or reached_end
                or (current - self._last_written) >= self._threshold
            )
            if should_write:
                self._last_written = current
        if should_write:
            self._persist(self._job)


class JobManager:
    """任务管理器。

    计算类任务（metrics/embed）进 2 线程池，IO 类任务（import/report/export）
    进 1 线程池；所有状态变化都遵守 pending→running→终态的状态机。

    Args:
        store: 档案库，用 ``upsert_job`` 持久化状态与耗时。
        compute_workers: 计算池线程数，默认 2。
        io_workers: IO 池线程数，默认 1。
        max_recent: 内存里保留的最近任务数，默认 200。
        progress_threshold: 进度落库阈值，默认 0.02。
    """

    def __init__(
        self,
        store: Store,
        *,
        compute_workers: int = 2,
        io_workers: int = 1,
        max_recent: int = 200,
        progress_threshold: float = 0.02,
    ) -> None:
        self._store = store
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._max_recent = max(1, max_recent)
        self._threshold = progress_threshold
        self._closed = False
        self._compute = ThreadPoolExecutor(
            max_workers=compute_workers, thread_name_prefix="molbench-compute"
        )
        self._io = ThreadPoolExecutor(
            max_workers=io_workers, thread_name_prefix="molbench-io"
        )

    def submit(
        self,
        kind: JobKind,
        fn: JobFn,
        payload: dict[str, Any] | None = None,
    ) -> str:
        """提交任务，返回 job_id。

        Args:
            kind: 任务类型。
            fn: 任务函数，签名为 ``fn(ctx)``。
            payload: 任务载荷，仅用于展示与落库。

        Returns:
            12 位十六进制任务 id。

        Raises:
            MBError: 类型非法（MB-1005）或任务池已关闭（MB-3003）。
        """
        if kind not in _KINDS:
            raise MBError(ErrorCode.INVALID_INPUT, f"未知任务类型：{kind}")
        with self._lock:
            if self._closed:
                raise MBError(ErrorCode.JOB_STATE, "任务池已关闭")
            job = Job(
                id=uuid.uuid4().hex[:12],
                kind=kind,
                payload=dict(payload or {}),
            )
            self._jobs[job.id] = job
            self._evict_locked()
            snapshot = self._snapshot_locked(job)
        try:
            self._store.upsert_job(snapshot)
        except MBError:
            with self._lock:
                self._jobs.pop(job.id, None)
            raise
        executor = self._io if kind in _IO_KINDS else self._compute
        executor.submit(self._execute, job, fn)
        return job.id

    def status(self, job_id: str) -> JobSnapshot:
        """取任务快照。

        Args:
            job_id: 任务 id。

        Returns:
            不可变快照。

        Raises:
            MBError: 任务不存在（MB-3004）。
        """
        with self._lock:
            return self._snapshot_locked(self._require_locked(job_id))

    def cancel(self, job_id: str) -> bool:
        """请求取消任务；排队中的任务立即置为 cancelled。

        Args:
            job_id: 任务 id。

        Returns:
            始终为 True。

        Raises:
            MBError: 任务不存在（MB-3004）或已结束（MB-3003）。
        """
        snapshot: JobSnapshot | None = None
        with self._lock:
            job = self._require_locked(job_id)
            if job.status in TERMINAL_STATUSES:
                raise MBError(ErrorCode.JOB_STATE, "任务已结束，无法取消")
            job.cancel_flag.set()
            if job.status == "pending":
                snapshot = self._finish_locked(job, "cancelled", "已取消")
        if snapshot is not None:
            self._persist_snapshot(snapshot)
        return True

    def list_recent(self, limit: int = 20) -> list[JobSnapshot]:
        """按提交时间倒序列出最近任务。

        Args:
            limit: 最多返回条数。

        Returns:
            快照列表。
        """
        with self._lock:
            jobs = reversed(list(self._jobs.values()))
            snapshots = [self._snapshot_locked(job) for job in jobs]
        return snapshots[: max(1, int(limit))]

    def shutdown(self, wait: bool = True) -> None:
        """取消未完成任务并关闭两个线程池；可重复调用。

        Args:
            wait: 是否等待正在执行的任务结束。
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
            pending = [
                job
                for job in self._jobs.values()
                if job.status not in TERMINAL_STATUSES
            ]
        for job in pending:
            job.cancel_flag.set()
        self._compute.shutdown(wait=wait, cancel_futures=True)
        self._io.shutdown(wait=wait, cancel_futures=True)
        snapshots: list[JobSnapshot] = []
        with self._lock:
            for job in self._jobs.values():
                if job.status == "pending":
                    snapshots.append(self._finish_locked(job, "cancelled", "已取消"))
        for snapshot in snapshots:
            self._persist_snapshot(snapshot)

    # ---------------------------------------------------------------- 内部

    def _require_locked(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise MBError(ErrorCode.JOB_NOT_FOUND, "任务不存在")
        return job

    def _snapshot_locked(self, job: Job) -> JobSnapshot:
        return JobSnapshot(
            id=job.id,
            kind=job.kind,
            status=job.status,
            progress=job.progress,
            stage=job.stage,
            message=job.message,
            payload=dict(job.payload),
            created_at=job.created_at,
            finished_at=job.finished_at,
            duration_ms=job.duration_ms,
        )

    def _transition_locked(self, job: Job, status: str) -> None:
        if status not in _ALLOWED[job.status]:
            raise MBError(
                ErrorCode.JOB_STATE,
                f"任务状态不允许从 {job.status} 变为 {status}",
            )
        job.status = status  # type: ignore[assignment]

    def _finish_locked(self, job: Job, status: str, message: str) -> JobSnapshot:
        self._transition_locked(job, status)
        job.finished_at = _now()
        delta = (job.finished_at - job.created_at).total_seconds()
        job.duration_ms = max(int(delta * 1000), 0)
        if status in {"done", "done_with_errors"}:
            job.progress = 1.0
        job.message = message
        return self._snapshot_locked(job)

    def _persist_snapshot(self, snapshot: JobSnapshot) -> None:
        try:
            self._store.upsert_job(snapshot)
        except MBError:
            logger.warning("任务状态落库失败：%s", snapshot.id, exc_info=True)

    def _persist_job(self, job: Job) -> None:
        with self._lock:
            snapshot = self._snapshot_locked(job)
        self._persist_snapshot(snapshot)

    def _reporter(self, job: Job) -> _ProgressReporter:
        return _ProgressReporter(job, self._lock, self._persist_job, self._threshold)

    def _evict_locked(self) -> None:
        overflow = len(self._jobs) - self._max_recent
        if overflow <= 0:
            return
        for job_id in list(self._jobs):
            if overflow <= 0:
                break
            if self._jobs[job_id].status in TERMINAL_STATUSES:
                del self._jobs[job_id]
                overflow -= 1

    def _execute(self, job: Job, fn: JobFn) -> None:
        snapshot: JobSnapshot | None = None
        with self._lock:
            if job.status == "cancelled":
                return
            if job.cancel_flag.is_set():
                snapshot = self._finish_locked(job, "cancelled", "已取消")
            else:
                self._transition_locked(job, "running")
                snapshot = self._snapshot_locked(job)
        if snapshot is not None:
            self._persist_snapshot(snapshot)
        if snapshot is not None and snapshot.status == "cancelled":
            return
        try:
            result = fn(JobContext(job, self._reporter(job)))
        except MBError as exc:
            self._fail(job, exc.message, cancelled=exc.code == ErrorCode.JOB_CANCELLED)
            return
        except Exception:  # noqa: BLE001 - 任务失败不得拖垮线程池
            logger.exception("任务执行失败：%s", job.id)
            self._fail(job, "任务执行失败", cancelled=False)
            return
        with self._lock:
            if job.cancel_flag.is_set():
                snapshot = self._finish_locked(job, "cancelled", "已取消")
            elif _has_errors(result):
                snapshot = self._finish_locked(job, "done_with_errors", "部分子任务失败")
            else:
                snapshot = self._finish_locked(job, "done", "完成")
        self._persist_snapshot(snapshot)

    def _fail(self, job: Job, message: str, *, cancelled: bool) -> None:
        with self._lock:
            if job.status in TERMINAL_STATUSES:
                return
            if job.cancel_flag.is_set():
                cancelled = True
            status = "cancelled" if cancelled else "failed"
            snapshot = self._finish_locked(job, status, message)
        self._persist_snapshot(snapshot)

    def __enter__(self) -> JobManager:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.shutdown(wait=True)


def _has_errors(result: Any) -> bool:
    """任务返回值里带非空 ``errors`` 时视为部分失败。"""
    if isinstance(result, Mapping):
        return bool(result.get("errors"))
    return False
