"""test_jobs.py —— 任务池、状态机、进度节流与协作式取消。

职责：验证计算/IO 池并发、状态迁移、2% 节流与取消落库。
依赖：pytest、molbench.services.jobs、molbench.services.store。
章节：02 §4.1、04 §6.9（TC-JOB-01-A / TC-JOB-03-A）。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from molbench.core.errors import ErrorCode, MBError
from molbench.services.jobs import JobManager, JobSnapshot
from molbench.services.store import Store


@pytest.fixture()
def workdir(tmp_path: Path) -> Path:
    """使用 conftest 提供的安全临时目录。"""
    return tmp_path


@pytest.fixture()
def store(workdir: Path) -> Iterator[Store]:
    db = Store(workdir / "jobs.db")
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def manager(store: Store) -> Iterator[JobManager]:
    instance = JobManager(store)
    try:
        yield instance
    finally:
        instance.shutdown(wait=True)


def _wait_status(
    manager: JobManager, job_id: str, expected: str, timeout: float = 5.0
) -> JobSnapshot:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = manager.status(job_id)
        if snapshot.status == expected:
            return snapshot
        time.sleep(0.005)
    raise AssertionError(f"任务 {job_id} 未在 {timeout}s 内进入 {expected}")


def _wait_terminal(
    manager: JobManager, job_id: str, timeout: float = 5.0
) -> JobSnapshot:
    terminal = {"done", "done_with_errors", "failed", "cancelled"}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = manager.status(job_id)
        if snapshot.status in terminal:
            return snapshot
        time.sleep(0.005)
    raise AssertionError(f"任务 {job_id} 未在 {timeout}s 内结束")


def test_done_job_persists_status_and_duration(
    manager: JobManager, store: Store
) -> None:
    def work(ctx) -> None:
        ctx.progress("S0_parse", 0.5)
        ctx.progress("S0_parse", 1.0)

    job_id = manager.submit("metrics", work, {"run_id": 1})
    snapshot = _wait_terminal(manager, job_id)
    assert snapshot.status == "done"
    assert snapshot.progress == pytest.approx(1.0)
    assert snapshot.stage == "S0_parse"
    assert snapshot.finished_at is not None
    assert snapshot.duration_ms >= 0
    assert snapshot.payload == {"run_id": 1}

    row = store.get_job(job_id)
    assert row is not None
    assert row.status == "done"
    assert row.progress == pytest.approx(1.0)
    assert row.duration_ms >= 0
    assert row.payload == {"run_id": 1}


def test_pending_to_running(manager: JobManager) -> None:
    started = threading.Event()
    release = threading.Event()

    def work(ctx) -> None:
        started.set()
        release.wait(5.0)

    job_id = manager.submit("metrics", work)
    try:
        _wait_status(manager, job_id, "running")
        assert started.wait(2.0)
        assert manager.status(job_id).status == "running"
    finally:
        release.set()
    assert _wait_terminal(manager, job_id).status == "done"


def test_unknown_job_and_kind(manager: JobManager) -> None:
    with pytest.raises(MBError) as info:
        manager.status("not-a-job")
    assert info.value.code == ErrorCode.JOB_NOT_FOUND

    with pytest.raises(MBError) as info:
        manager.submit("unknown", lambda ctx: None)  # type: ignore[arg-type]
    assert info.value.code == ErrorCode.INVALID_INPUT


def test_failed_job(manager: JobManager, store: Store) -> None:
    def boom(ctx) -> None:
        raise RuntimeError("boom")

    job_id = manager.submit("embed", boom)
    snapshot = _wait_terminal(manager, job_id)
    assert snapshot.status == "failed"
    assert snapshot.message == "任务执行失败"
    row = store.get_job(job_id)
    assert row is not None
    assert row.status == "failed"


def test_job_cancelled_error_maps_to_cancelled(manager: JobManager) -> None:
    def stop(ctx) -> None:
        raise MBError(ErrorCode.JOB_CANCELLED, "用户取消")

    job_id = manager.submit("metrics", stop)
    assert _wait_terminal(manager, job_id).status == "cancelled"


def test_partial_failure_marks_done_with_errors(manager: JobManager) -> None:
    def partial(ctx) -> dict[str, list[str]]:
        return {"errors": ["fcd 失败"]}

    job_id = manager.submit("metrics", partial)
    snapshot = _wait_terminal(manager, job_id)
    assert snapshot.status == "done_with_errors"
    assert snapshot.progress == pytest.approx(1.0)


def test_cancel_running_job(manager: JobManager, store: Store) -> None:
    def spin(ctx) -> None:
        while not ctx.cancel():
            time.sleep(0.005)

    job_id = manager.submit("metrics", spin)
    _wait_status(manager, job_id, "running")
    assert manager.cancel(job_id) is True
    snapshot = _wait_terminal(manager, job_id)
    assert snapshot.status == "cancelled"
    assert snapshot.duration_ms >= 0

    row = store.get_job(job_id)
    assert row is not None
    assert row.status == "cancelled"
    assert row.finished_at is not None


def test_cancel_pending_job_marks_cancelled(store: Store) -> None:
    manager = JobManager(store, compute_workers=1)
    release = threading.Event()
    running = threading.Event()

    def blocker(ctx) -> None:
        running.set()
        while not release.is_set():
            if ctx.cancel():
                return
            time.sleep(0.005)

    def should_not_run(ctx) -> None:
        raise AssertionError("已取消的排队任务不应被执行")

    blocker_id = manager.submit("metrics", blocker)
    try:
        assert running.wait(2.0)
        queued_id = manager.submit("metrics", should_not_run)
        assert manager.status(queued_id).status == "pending"
        manager.cancel(queued_id)
        assert manager.status(queued_id).status == "cancelled"
        assert manager.status(queued_id).finished_at is not None
    finally:
        release.set()
        _wait_terminal(manager, blocker_id)
        manager.shutdown(wait=True)


def test_cancel_finished_job_raises_state(manager: JobManager) -> None:
    job_id = manager.submit("metrics", lambda ctx: None)
    _wait_terminal(manager, job_id)
    with pytest.raises(MBError) as info:
        manager.cancel(job_id)
    assert info.value.code == ErrorCode.JOB_STATE


def test_progress_is_throttled(manager: JobManager) -> None:
    recorded: list[tuple[str, float]] = []

    class RecordingStore:
        def __init__(self, inner: Store) -> None:
            self.inner = inner

        def upsert_job(self, job: JobSnapshot) -> None:
            recorded.append((job.status, job.progress))
            self.inner.upsert_job(job)

    recording = RecordingStore(manager._store)  # noqa: SLF001 - 测试节流需要计数
    throttled = JobManager(recording)  # type: ignore[arg-type]
    try:

        def work(ctx) -> None:
            for step in range(101):
                ctx.progress("S1_fingerprint", step / 100)

        job_id = throttled.submit("metrics", work)
        snapshot = _wait_terminal(throttled, job_id)
    finally:
        throttled.shutdown(wait=True)

    assert snapshot.progress == pytest.approx(1.0)
    running_writes = [frac for status, frac in recorded if status == "running"]
    assert 10 <= len(running_writes) < 70
    assert recorded[-1][0] == "done"


def test_compute_pool_runs_two_at_a_time(manager: JobManager) -> None:
    lock = threading.Lock()
    active = 0
    peak = 0

    def work(ctx) -> None:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1

    job_ids = [manager.submit("metrics", work) for _ in range(6)]
    for job_id in job_ids:
        assert _wait_terminal(manager, job_id, timeout=10.0).status == "done"
    assert peak == 2


def test_io_pool_runs_one_at_a_time(manager: JobManager) -> None:
    lock = threading.Lock()
    active = 0
    peak = 0

    def work(ctx) -> None:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1

    job_ids = [manager.submit("export", work) for _ in range(3)]
    for job_id in job_ids:
        assert _wait_terminal(manager, job_id, timeout=10.0).status == "done"
    assert peak == 1


def test_list_recent_returns_newest_first(manager: JobManager) -> None:
    job_ids = []
    for _ in range(3):
        job_id = manager.submit("metrics", lambda ctx: None)
        _wait_terminal(manager, job_id)
        job_ids.append(job_id)
    recent = manager.list_recent(2)
    assert [item.id for item in recent] == [job_ids[2], job_ids[1]]
    assert len(manager.list_recent(10)) == 3


def test_shutdown_cancels_unfinished_jobs(store: Store) -> None:
    manager = JobManager(store, compute_workers=1)

    def spin(ctx) -> None:
        while not ctx.cancel():
            time.sleep(0.005)

    first = manager.submit("metrics", spin)
    second = manager.submit("metrics", spin)
    _wait_status(manager, first, "running")
    manager.shutdown(wait=True)
    assert manager.status(first).status == "cancelled"
    assert manager.status(second).status in {"cancelled", "running"}
    manager.shutdown(wait=True)
    with pytest.raises(MBError) as info:
        manager.submit("metrics", lambda ctx: None)
    assert info.value.code == ErrorCode.JOB_STATE
