"""test_store.py —— 档案库 schema、DAO、单写者并发与生命周期。

职责：验证 8 张表迁移、DAO 往返、级联删除与并发写安全。
依赖：pytest、molbench.services.store、molbench.core.types。
章节：02 §4.3、04 §6.2（TC-ARC-03-A 与 R-02 压测）。
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import Dataset, DatasetRole, MetricValue
from molbench.services.store import Store

_TABLES = {
    "projects",
    "datasets",
    "runs",
    "metrics",
    "comparisons",
    "jobs",
    "reports",
    "app_meta",
}


@pytest.fixture()
def workdir(tmp_path: Path) -> Path:
    """使用 conftest 提供的安全临时目录。"""
    return tmp_path


@pytest.fixture()
def store(workdir: Path) -> Iterator[Store]:
    db = Store(workdir / "molbench.db")
    try:
        yield db
    finally:
        db.close()


def _dataset(
    project_id: int,
    sha256: str,
    *,
    role: DatasetRole = DatasetRole.GENERATED,
    label: str = "model-a",
) -> Dataset:
    return Dataset(
        dataset_id=0,
        project_id=project_id,
        role=role,
        label=label,
        path=Path("generated.csv"),
        sha256=sha256,
        n_total=10,
        n_valid=9,
        n_unique=8,
        encoding="utf-8",
        pipeline_id="pipe-1",
    )


def _metric(key: str, value: float, n_eff: int = 10) -> MetricValue:
    return MetricValue(key=key, value=value, ci=(value - 0.1, value + 0.1), n_eff=n_eff)


def test_migrate_creates_eight_tables(workdir: Path) -> None:
    db_path = workdir / "schema.db"
    with Store(db_path) as db:
        db.migrate()
        db.migrate()
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in rows}
        version = conn.execute(
            "SELECT value FROM app_meta WHERE key = 'schema_version'"
        ).fetchone()
    finally:
        conn.close()
    assert tables >= _TABLES
    assert version is not None
    assert version[0] == "1"


def test_migrate_rejects_newer_schema(workdir: Path) -> None:
    db_path = workdir / "future.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE app_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO app_meta(key, value) VALUES('schema_version', '999')")
    conn.commit()
    conn.close()
    with pytest.raises(MBError) as info:
        Store(db_path)
    assert info.value.code == ErrorCode.ENV_INCOMPATIBLE


def test_project_crud(store: Store) -> None:
    project_id = store.create_project("  demo  ", "描述")
    project = store.get_project(project_id)
    assert project is not None
    assert project.name == "demo"
    assert project.description == "描述"
    assert [row.id for row in store.list_projects()] == [project_id]

    with pytest.raises(MBError) as info:
        store.create_project("demo")
    assert info.value.code == ErrorCode.INVALID_INPUT

    with pytest.raises(MBError) as info:
        store.create_project("   ")
    assert info.value.code == ErrorCode.INVALID_INPUT

    store.delete_project(project_id)
    assert store.get_project(project_id) is None
    with pytest.raises(MBError) as info:
        store.delete_project(project_id)
    assert info.value.code == ErrorCode.PROJECT_NOT_FOUND


def test_dataset_dao(store: Store) -> None:
    project_id = store.create_project("p")
    dataset = _dataset(project_id, "sha-a")
    dataset_id = store.add_dataset(project_id, dataset)

    fetched = store.get_dataset(dataset_id)
    assert fetched is not None
    assert fetched.role is DatasetRole.GENERATED
    assert fetched.sha256 == "sha-a"
    assert fetched.n_rows == 10
    assert store.find_dataset_by_hash(project_id, "sha-a") == fetched
    assert store.find_dataset_by_hash(project_id, "missing") is None
    assert [row.id for row in store.list_datasets(project_id)] == [dataset_id]

    with pytest.raises(MBError) as info:
        store.add_dataset(project_id, _dataset(project_id, "sha-a"))
    assert info.value.code == ErrorCode.DUPLICATE_DATASET

    with pytest.raises(MBError) as info:
        store.add_dataset(9999, _dataset(9999, "sha-b"))
    assert info.value.code == ErrorCode.PROJECT_NOT_FOUND


def test_run_finish_and_metrics(store: Store) -> None:
    project_id = store.create_project("p")
    dataset_id = store.add_dataset(project_id, _dataset(project_id, "sha-run"))
    run_id = store.create_run(
        project_id,
        dataset_id,
        model_label="model-a",
        pipeline_id="pipe-1",
        seed=42,
        config={"b": 2, "a": 1},
    )
    pending = store.get_run(run_id)
    assert pending is not None
    assert pending.status == "pending"
    assert pending.config_json == '{"a": 1, "b": 2}'

    store.finish_run(run_id, "done")
    finished = store.get_run(run_id)
    assert finished is not None
    assert finished.status == "done"
    assert finished.finished_at is not None
    assert finished.duration_ms >= 0
    assert [row.id for row in store.list_runs(project_id)] == [run_id]

    values = [_metric(f"m{i}", i / 10) for i in range(18)]
    store.save_metrics(run_id, values)
    metrics = store.get_metrics(run_id)
    assert len(metrics) == 18
    assert metrics["m3"].value == pytest.approx(0.3)
    assert metrics["m3"].ci_low == pytest.approx(0.2)

    store.save_metrics(run_id, [_metric("m3", 0.99)])
    metrics = store.get_metrics(run_id)
    assert len(metrics) == 18
    assert metrics["m3"].value == pytest.approx(0.99)

    assert store.get_metrics(12345) == {}
    with pytest.raises(MBError):
        store.save_metrics(12345, [_metric("x", 1.0)])
    with pytest.raises(MBError) as info:
        store.finish_run(run_id, "running")
    assert info.value.code == ErrorCode.INVALID_INPUT


def test_comparison_and_reports(store: Store) -> None:
    project_id = store.create_project("p")
    comparison_id = store.create_comparison(
        project_id, "对比一", [1, 2, 3], {"alpha": 0.05}
    )
    comparison = store.get_comparison(comparison_id)
    assert comparison is not None
    assert comparison.run_ids_json == "[1, 2, 3]"
    assert comparison.config_json == '{"alpha": 0.05}'
    assert [row.id for row in store.list_comparisons(project_id)] == [comparison_id]

    report_id = store.add_report(
        comparison_id, "html", Path("reports/r.html"), {"tool": "1.0.0"}
    )
    reports = store.list_reports(comparison_id)
    assert [row.id for row in reports] == [report_id]
    assert reports[0].kind == "html"
    assert reports[0].path.endswith("r.html")
    assert store.list_reports() == reports

    with pytest.raises(MBError):
        store.add_report(9999, "html", Path("x.html"), {})


def test_job_upsert_and_get(store: Store) -> None:
    job = SimpleNamespace(
        id="abc123",
        kind="metrics",
        status="running",
        progress=0.4,
        stage="S2_basic",
        message="计算中",
        payload={"run_id": 7},
        created_at="2026-12-02T10:00:00+08:00",
        finished_at=None,
        duration_ms=0,
    )
    store.upsert_job(job)
    row = store.get_job("abc123")
    assert row is not None
    assert row.status == "running"
    assert row.payload == {"run_id": 7}
    assert row.stage == "S2_basic"

    job.status = "done"
    job.progress = 1.0
    job.finished_at = "2026-12-02T10:00:05+08:00"
    job.duration_ms = 5000
    store.upsert_job(job)
    row = store.get_job("abc123")
    assert row is not None
    assert row.status == "done"
    assert row.duration_ms == 5000
    assert store.get_job("missing") is None


def test_delete_run_removes_metrics(store: Store) -> None:
    project_id = store.create_project("p")
    dataset_id = store.add_dataset(project_id, _dataset(project_id, "sha-del"))
    run_id = store.create_run(
        project_id,
        dataset_id,
        model_label="m",
        pipeline_id="pipe-1",
        seed=1,
        config={},
    )
    store.save_metrics(run_id, [_metric("validity", 1.0)])
    store.delete_run(run_id)
    assert store.get_run(run_id) is None
    assert store.get_metrics(run_id) == {}
    with pytest.raises(MBError):
        store.delete_run(run_id)


def test_delete_project_cascades(store: Store) -> None:
    project_id = store.create_project("p")
    dataset_id = store.add_dataset(project_id, _dataset(project_id, "sha-cascade"))
    run_id = store.create_run(
        project_id,
        dataset_id,
        model_label="m",
        pipeline_id="pipe-1",
        seed=1,
        config={},
    )
    store.save_metrics(run_id, [_metric("validity", 1.0)])
    comparison_id = store.create_comparison(project_id, "c", [run_id], {})
    store.add_report(comparison_id, "xlsx", Path("x.xlsx"), {})

    store.delete_project(project_id)

    assert store.list_datasets(project_id) == []
    assert store.list_runs(project_id) == []
    assert store.get_metrics(run_id) == {}
    assert store.list_comparisons(project_id) == []
    assert store.list_reports(comparison_id) == []


def test_concurrent_writes_no_database_locked(store: Store) -> None:
    errors: list[Exception] = []

    def writer(prefix: str) -> None:
        try:
            for index in range(100):
                store.create_project(f"{prefix}-{index}")
        except Exception as exc:  # noqa: BLE001 - 测试收集线程异常
            errors.append(exc)

    def reader() -> None:
        try:
            for _ in range(100):
                store.list_projects()
        except Exception as exc:  # noqa: BLE001 - 测试收集线程异常
            errors.append(exc)

    writers = [
        threading.Thread(target=writer, args=("w1",)),
        threading.Thread(target=writer, args=("w2",)),
    ]
    readers = [threading.Thread(target=reader) for _ in range(2)]
    for thread in [*writers, *readers]:
        thread.start()
    for thread in [*writers, *readers]:
        thread.join(timeout=60)

    assert errors == []
    projects = store.list_projects()
    assert len(projects) == 200
    names = {row.name for row in projects}
    assert {f"w1-{i}" for i in range(100)} <= names
    assert {f"w2-{i}" for i in range(100)} <= names


def test_close_stops_writer_and_reads(workdir: Path) -> None:
    db = Store(workdir / "close.db")
    project_id = db.create_project("p")
    assert db.get_project(project_id) is not None
    db.close()
    db.close()
    with pytest.raises(MBError) as info:
        db.create_project("after-close")
    assert info.value.code == ErrorCode.DB_WRITE_FAILED
    with pytest.raises(MBError) as info:
        db.get_project(project_id)
    assert info.value.code == ErrorCode.DB_WRITE_FAILED
