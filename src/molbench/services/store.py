"""store.py —— SQLite 档案库与 DAO。

职责：8 张表的幂等迁移、DAO、单写者写队列（R-02）与只读连接。
依赖：标准库 sqlite3/queue/threading；molbench.core.errors；molbench.core.types。
章节：02 §4.3、01 §6、04 §6.2（写操作一律 queue.Queue + BEGIN IMMEDIATE）。
"""

from __future__ import annotations

import contextlib
import json
import queue
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, TypeVar
from urllib.parse import quote

from molbench import SCHEMA_VERSION
from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import Dataset, DatasetRole, MetricValue

T = TypeVar("T")
_TERMINAL_RUN = frozenset({"done", "failed", "cancelled"})

_META_DDL = """CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL)"""

_SCHEMA: tuple[str, ...] = (
    _META_DDL,
    """CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    role TEXT NOT NULL, model_label TEXT NOT NULL DEFAULT '',
    file_name TEXT NOT NULL, sha256 TEXT NOT NULL,
    encoding TEXT NOT NULL DEFAULT '', n_rows INTEGER NOT NULL DEFAULT 0,
    n_valid INTEGER NOT NULL DEFAULT 0, n_unique INTEGER NOT NULL DEFAULT 0,
    imported_at TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
    UNIQUE (project_id, sha256))""",
    """CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    model_label TEXT NOT NULL DEFAULT '', pipeline_id TEXT NOT NULL DEFAULT '',
    seed INTEGER NOT NULL DEFAULT 42, status TEXT NOT NULL DEFAULT 'pending',
    started_at TEXT NOT NULL, finished_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0, error TEXT,
    config_json TEXT NOT NULL DEFAULT '{}')""",
    """CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    metric_key TEXT NOT NULL, metric_version TEXT NOT NULL DEFAULT '1.0.0',
    value REAL, ci_low REAL, ci_high REAL, n_eff INTEGER NOT NULL DEFAULT 0,
    params_json TEXT NOT NULL DEFAULT '{}', note TEXT, created_at TEXT NOT NULL,
    UNIQUE (run_id, metric_key))""",
    """CREATE TABLE IF NOT EXISTS comparisons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL, run_ids_json TEXT NOT NULL DEFAULT '[]',
    config_json TEXT NOT NULL DEFAULT '{}',
    summary_text TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,
    progress REAL NOT NULL DEFAULT 0.0, stage TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '', payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL, finished_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    comparison_id INTEGER NOT NULL REFERENCES comparisons(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, path TEXT NOT NULL,
    manifest_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)""",
)

_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_datasets_project ON datasets(project_id)",
    "CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, id)",
    "CREATE INDEX IF NOT EXISTS idx_metrics_run ON metrics(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_comparisons_project ON comparisons(project_id)",
    "CREATE INDEX IF NOT EXISTS idx_reports_comparison ON reports(comparison_id)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at)",
)


def _now() -> str:
    """返回带时区的 ISO 8601 当前时间。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _dt_str(value: datetime | str | None) -> str | None:
    """把 datetime 或字符串统一成 ISO 8601 字符串。"""
    if value is None or isinstance(value, str):
        return value
    return value.isoformat(timespec="seconds")


def _elapsed_ms(started_at: str | None) -> int:
    """从 ISO 起始时间算到现在的毫秒数，解析失败返回 0。"""
    if not started_at:
        return 0
    try:
        start = datetime.fromisoformat(started_at)
    except ValueError:
        return 0
    return max(int((datetime.now().astimezone() - start).total_seconds() * 1000), 0)


def _dumps(
    value: Any,
    label: str,
    *,
    default: Callable[[Any], Any] | None = None,
) -> str:
    """序列化 JSON；失败时抛 MB-1005，保证写方法不泄露 TypeError。"""
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=default)
    except (TypeError, ValueError) as exc:
        raise MBError(
            ErrorCode.INVALID_INPUT, f"{label}无法序列化", detail=str(exc)
        ) from exc


@dataclass(frozen=True, slots=True)
class ProjectRow:
    """projects 表的一行。"""

    id: int
    name: str
    description: str
    created_at: str

    @property
    def project_id(self) -> int:
        return self.id


@dataclass(frozen=True, slots=True)
class DatasetRow:
    """datasets 表的一行。

    ``file_name`` 存完整路径（v1.0 起），``path`` 属性直接给出 ``Path``。
    另提供 ``dataset_id`` / ``label`` / ``n_total`` 三个别名，供能力层统一使用。
    """

    id: int
    project_id: int
    role: DatasetRole
    model_label: str
    file_name: str
    sha256: str
    encoding: str
    n_rows: int
    n_valid: int
    n_unique: int
    imported_at: str
    notes: str

    @property
    def dataset_id(self) -> int:
        return self.id

    @property
    def label(self) -> str:
        return self.model_label

    @property
    def path(self):
        from pathlib import Path

        return Path(self.file_name)

    @property
    def n_total(self) -> int:
        return self.n_rows


@dataclass(frozen=True, slots=True)
class RunRow:
    """runs 表的一行。"""

    id: int
    project_id: int
    dataset_id: int
    model_label: str
    pipeline_id: str
    seed: int
    status: str
    started_at: str
    finished_at: str | None
    duration_ms: int
    error: str | None
    config_json: str

    @property
    def run_id(self) -> int:
        return self.id


@dataclass(frozen=True, slots=True)
class MetricRow:
    """metrics 表的一行。"""

    id: int
    run_id: int
    metric_key: str
    metric_version: str
    value: float | None
    ci_low: float | None
    ci_high: float | None
    n_eff: int
    params_json: str
    note: str | None
    created_at: str


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    """comparisons 表的一行。"""

    id: int
    project_id: int
    name: str
    run_ids_json: str
    config_json: str
    summary_text: str
    created_at: str


@dataclass(frozen=True, slots=True)
class ReportRow:
    """reports 表的一行。"""

    id: int
    project_id: int
    comparison_id: int
    kind: str
    path: str
    manifest_json: str
    created_at: str


@dataclass(frozen=True, slots=True)
class JobRow:
    """jobs 表的一行；payload 以 JSON 字符串落库。"""

    id: str
    kind: str
    status: str
    progress: float
    stage: str
    message: str
    payload_json: str
    created_at: str
    finished_at: str | None
    duration_ms: int

    @property
    def payload(self) -> dict[str, Any]:
        """把 payload_json 还原成字典，坏数据返回空字典。"""
        try:
            data = json.loads(self.payload_json)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}


class JobRecord(Protocol):
    """store 写任务表所需的最小字段集合，避免 services 内部循环导入。"""

    id: str
    kind: str
    status: str
    progress: float
    stage: str
    message: str
    payload: dict[str, Any]
    created_at: datetime | str
    finished_at: datetime | None
    duration_ms: int


@dataclass(slots=True)
class _WriteRequest:
    fn: Callable[[sqlite3.Connection], Any]
    value: Any = None
    error: Exception | None = None
    done: threading.Event = field(default_factory=threading.Event)


class Store:
    """单文件 SQLite 档案库。

    写操作全部投递给专用 writer 线程串行执行（BEGIN IMMEDIATE），读操作使用
    本线程私有的只读连接，因此多线程并发读写不会出现 ``database is locked``。

    Args:
        db_path: 数据库文件路径；父目录不存在时自动创建。
        timeout: 写请求等待 writer 完成的最长秒数。
    """

    def __init__(self, db_path: Path | str, *, timeout: float = 30.0) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._timeout = timeout
        self._queue: queue.Queue[_WriteRequest | None] = queue.Queue()
        self._close_lock = threading.Lock()
        self._closed = False
        self._read_local = threading.local()
        self._read_conns: set[sqlite3.Connection] = set()
        self._read_lock = threading.Lock()
        self._writer = threading.Thread(
            target=self._writer_loop, name="molbench-db-writer", daemon=True
        )
        self._writer.start()
        try:
            self.migrate()
        except BaseException:
            self.close()
            raise

    # ---------------------------------------------------------------- 写路径

    def _writer_loop(self) -> None:
        """writer 线程：串行执行写请求，每条请求一个事务。"""
        conn = sqlite3.connect(str(self._db_path), timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            while True:
                request = self._queue.get()
                if request is None:
                    break
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    request.value = request.fn(conn)
                    conn.commit()
                except Exception as exc:  # noqa: BLE001 - 错误交给调用方翻译
                    request.error = exc
                    with contextlib.suppress(sqlite3.Error):
                        conn.execute("ROLLBACK")
                finally:
                    request.done.set()
        finally:
            conn.close()

    def _submit(self, fn: Callable[[sqlite3.Connection], T]) -> T:
        """投递写请求并等待结果；失败时翻译为 MBError。"""
        request: _WriteRequest = _WriteRequest(fn=fn)
        with self._close_lock:
            if self._closed:
                raise MBError(ErrorCode.DB_WRITE_FAILED, "档案库已关闭")
            self._queue.put(request)
        if not request.done.wait(self._timeout):
            raise MBError(
                ErrorCode.DB_WRITE_FAILED, "档案库写入超时", detail="writer timeout"
            )
        if request.error is not None:
            raise self._translate(request.error)
        return request.value

    def _translate(self, exc: Exception) -> MBError:
        """把底层异常翻译成用户可见的 MBError。"""
        if isinstance(exc, MBError):
            return exc
        if isinstance(exc, sqlite3.IntegrityError):
            text = str(exc)
            if "projects.name" in text:
                return MBError(ErrorCode.INVALID_INPUT, "项目名称已存在", detail=text)
            if "datasets" in text:
                return MBError(
                    ErrorCode.DUPLICATE_DATASET, "该文件已登记到当前项目", detail=text
                )
            return MBError(ErrorCode.INVALID_INPUT, "数据不满足唯一性约束", detail=text)
        if isinstance(exc, sqlite3.Error):
            return MBError(ErrorCode.DB_WRITE_FAILED, "档案库写入失败", detail=str(exc))
        return MBError(
            ErrorCode.DB_WRITE_FAILED,
            "档案库写入失败",
            detail=f"{type(exc).__name__}: {exc}",
        )

    def _write(self, sql: str, params: Sequence[Any] = ()) -> int:
        """执行单条写 SQL，返回 lastrowid。"""

        def op(conn: sqlite3.Connection) -> int:
            return int(conn.execute(sql, params).lastrowid or 0)

        return self._submit(op)

    # ---------------------------------------------------------------- 读路径

    def _ensure_open(self) -> None:
        if self._closed:
            raise MBError(ErrorCode.DB_WRITE_FAILED, "档案库已关闭")

    def _reader(self) -> sqlite3.Connection:
        """取本线程的只读连接（URI mode=ro + query_only）。"""
        self._ensure_open()
        conn = getattr(self._read_local, "conn", None)
        if conn is not None:
            return conn
        uri = f"file:{quote(self._db_path.resolve().as_posix(), safe='/:')}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA query_only=ON")
        self._read_local.conn = conn
        with self._read_lock:
            self._read_conns.add(conn)
        return conn

    def _read(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        """执行只读查询并返回全部行。"""
        try:
            return self._reader().execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise MBError(
                ErrorCode.DB_WRITE_FAILED, "档案库读取失败", detail=str(exc)
            ) from exc

    @staticmethod
    def _exists(conn: sqlite3.Connection, sql: str, params: Sequence[Any]) -> bool:
        return conn.execute(sql, params).fetchone() is not None

    @classmethod
    def _require_project(cls, conn: sqlite3.Connection, project_id: int) -> None:
        if not cls._exists(conn, "SELECT 1 FROM projects WHERE id = ?", (project_id,)):
            raise MBError(ErrorCode.PROJECT_NOT_FOUND, "项目不存在")

    # ---------------------------------------------------------------- 迁移

    def migrate(self) -> None:
        """按 app_meta.schema_version 建表或升级；重复调用无副作用。"""
        self._submit(self._migrate_conn)

    @staticmethod
    def _migrate_conn(conn: sqlite3.Connection) -> None:
        conn.execute(_META_DDL)
        row = conn.execute(
            "SELECT value FROM app_meta WHERE key = 'schema_version'"
        ).fetchone()
        current = int(row["value"]) if row is not None else 0
        if current > SCHEMA_VERSION:
            raise MBError(
                ErrorCode.ENV_INCOMPATIBLE,
                "档案库版本高于当前软件",
                detail=f"db={current} app={SCHEMA_VERSION}",
            )
        for statement in _SCHEMA:
            conn.execute(statement)
        for statement in _INDEXES:
            conn.execute(statement)
        if current < SCHEMA_VERSION:
            conn.execute(
                "INSERT INTO app_meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(SCHEMA_VERSION),),
            )

    # ---------------------------------------------------------------- 项目

    def create_project(self, name: str, description: str = "") -> int:
        """新建项目并返回主键。

        Args:
            name: 项目名，全局唯一且不能为空。
            description: 项目描述。

        Returns:
            新项目的 ``id``。

        Raises:
            MBError: 名称为空或重名（MB-1005）。
        """
        clean = name.strip()
        if not clean:
            raise MBError(ErrorCode.INVALID_INPUT, "项目名称不能为空")
        return self._write(
            "INSERT INTO projects(name, description, created_at) VALUES(?, ?, ?)",
            (clean, description, _now()),
        )

    def list_projects(self) -> list[ProjectRow]:
        """按新建时间倒序列出全部项目。"""
        rows = self._read(
            "SELECT id, name, description, created_at FROM projects ORDER BY id DESC"
        )
        return [ProjectRow(*row) for row in rows]

    def get_project(self, project_id: int) -> ProjectRow | None:
        """按主键取项目，不存在返回 None。"""
        rows = self._read(
            "SELECT id, name, description, created_at FROM projects WHERE id = ?",
            (project_id,),
        )
        return ProjectRow(*rows[0]) if rows else None

    def delete_project(self, project_id: int) -> None:
        """删除项目并级联清理其数据集、批次、指标、对比与报告记录。

        Raises:
            MBError: 项目不存在（MB-5006）。
        """

        def op(conn: sqlite3.Connection) -> None:
            self._require_project(conn, project_id)
            conn.execute(
                "DELETE FROM metrics WHERE run_id IN "
                "(SELECT id FROM runs WHERE project_id = ?)",
                (project_id,),
            )
            conn.execute(
                "DELETE FROM reports WHERE project_id = ? OR comparison_id IN "
                "(SELECT id FROM comparisons WHERE project_id = ?)",
                (project_id, project_id),
            )
            conn.execute("DELETE FROM comparisons WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM runs WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM datasets WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

        self._submit(op)

    # ---------------------------------------------------------------- 数据集

    def add_dataset(self, project_id: int, dataset: Dataset) -> int:
        """登记数据集并返回主键。

        Args:
            project_id: 所属项目。
            dataset: 解析后得到的数据集元信息。

        Returns:
            新数据集的 ``id``。

        Raises:
            MBError: 项目不存在（MB-5006）或同项目哈希重复（MB-5003）。
        """
        params = (
            project_id,
            dataset.role.value,
            dataset.label,
            str(dataset.path),
            dataset.sha256,
            dataset.encoding,
            dataset.n_total,
            dataset.n_valid,
            dataset.n_unique,
            _now(),
            "",
        )

        def op(conn: sqlite3.Connection) -> int:
            self._require_project(conn, project_id)
            cur = conn.execute(
                "INSERT INTO datasets(project_id, role, model_label, file_name, "
                "sha256, encoding, n_rows, n_valid, n_unique, imported_at, notes) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                params,
            )
            return int(cur.lastrowid or 0)

        return self._submit(op)

    def find_dataset_by_hash(self, project_id: int, sha256: str) -> DatasetRow | None:
        """按项目 + 内容哈希查找数据集，用于重复上传检测。"""
        rows = self._read(
            f"SELECT {_DATASET_COLS} FROM datasets WHERE project_id = ? AND sha256 = ?",
            (project_id, sha256),
        )
        return _dataset_row(rows[0]) if rows else None

    def list_datasets(self, project_id: int) -> list[DatasetRow]:
        """列出项目下的数据集，新登记的在前。"""
        rows = self._read(
            f"SELECT {_DATASET_COLS} FROM datasets "
            "WHERE project_id = ? ORDER BY id DESC",
            (project_id,),
        )
        return [_dataset_row(row) for row in rows]

    def get_dataset(self, dataset_id: int) -> DatasetRow | None:
        """按主键取数据集，不存在返回 None。"""
        rows = self._read(
            f"SELECT {_DATASET_COLS} FROM datasets WHERE id = ?", (dataset_id,)
        )
        return _dataset_row(rows[0]) if rows else None

    # ---------------------------------------------------------------- 批次

    def create_run(
        self,
        project_id: int,
        dataset_id: int,
        *,
        model_label: str,
        pipeline_id: str,
        seed: int,
        config: dict[str, Any],
    ) -> int:
        """创建评测批次，状态初始为 pending。

        Args:
            project_id: 所属项目。
            dataset_id: 输入数据集。
            model_label: 模型展示名。
            pipeline_id: 标准化管线标识。
            seed: 随机种子。
            config: 本次批次配置，按排序后的 JSON 落库。

        Returns:
            新批次的 ``id``。

        Raises:
            MBError: 项目或数据集不存在（MB-5005/MB-5006）。
        """
        config_json = _dumps(config, "批次配置")

        def op(conn: sqlite3.Connection) -> int:
            self._require_project(conn, project_id)
            if not self._exists(
                conn, "SELECT 1 FROM datasets WHERE id = ?", (dataset_id,)
            ):
                raise MBError(ErrorCode.DATASET_NOT_FOUND, "数据集不存在")
            cur = conn.execute(
                "INSERT INTO runs(project_id, dataset_id, model_label, "
                "pipeline_id, seed, status, started_at, config_json) "
                "VALUES(?, ?, ?, ?, ?, 'pending', ?, ?)",
                (
                    project_id,
                    dataset_id,
                    model_label,
                    pipeline_id,
                    seed,
                    _now(),
                    config_json,
                ),
            )
            return int(cur.lastrowid or 0)

        return self._submit(op)

    def finish_run(self, run_id: int, status: str, error: str | None = None) -> None:
        """结束批次并记录耗时。

        Args:
            run_id: 批次主键。
            status: 终态，取 done/failed/cancelled。
            error: 失败原因，可空。

        Raises:
            MBError: 批次不存在或状态非法（MB-1005）。
        """
        if status not in _TERMINAL_RUN:
            raise MBError(ErrorCode.INVALID_INPUT, f"非法的批次终态：{status}")

        def op(conn: sqlite3.Connection) -> None:
            row = conn.execute(
                "SELECT started_at FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise MBError(ErrorCode.INVALID_INPUT, "批次不存在")
            conn.execute(
                "UPDATE runs SET status = ?, finished_at = ?, duration_ms = ?, "
                "error = ? WHERE id = ?",
                (status, _now(), _elapsed_ms(row["started_at"]), error, run_id),
            )

        self._submit(op)

    def list_runs(self, project_id: int, limit: int = 50) -> list[RunRow]:
        """列出项目下的批次，最新的在前。"""
        rows = self._read(
            f"SELECT {_RUN_COLS} FROM runs WHERE project_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (project_id, max(1, int(limit))),
        )
        return [RunRow(*row) for row in rows]

    def get_run(self, run_id: int) -> RunRow | None:
        """按主键取批次，不存在返回 None。"""
        rows = self._read(f"SELECT {_RUN_COLS} FROM runs WHERE id = ?", (run_id,))
        return RunRow(*rows[0]) if rows else None

    # ---------------------------------------------------------------- 指标

    def save_metrics(self, run_id: int, values: Sequence[MetricValue]) -> None:
        """在同一事务内批量写入或覆盖该批次的指标。

        Args:
            run_id: 批次主键。
            values: 指标结果序列；同一 ``key`` 覆盖旧值。

        Raises:
            MBError: 批次不存在（MB-1005）或写入失败（MB-4004）。
        """
        now = _now()
        rows = [
            (
                run_id,
                item.key,
                item.version,
                item.value,
                item.ci[0] if item.ci else None,
                item.ci[1] if item.ci else None,
                item.n_eff,
                "{}",
                item.note,
                now,
            )
            for item in values
        ]

        def op(conn: sqlite3.Connection) -> None:
            if not self._exists(conn, "SELECT 1 FROM runs WHERE id = ?", (run_id,)):
                raise MBError(ErrorCode.INVALID_INPUT, "批次不存在")
            conn.executemany(
                "INSERT INTO metrics(run_id, metric_key, metric_version, value, "
                "ci_low, ci_high, n_eff, params_json, note, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(run_id, metric_key) DO UPDATE SET "
                "metric_version = excluded.metric_version, value = excluded.value, "
                "ci_low = excluded.ci_low, ci_high = excluded.ci_high, "
                "n_eff = excluded.n_eff, note = excluded.note, "
                "created_at = excluded.created_at",
                rows,
            )

        self._submit(op)

    def get_metrics(self, run_id: int) -> dict[str, MetricRow]:
        """取批次的全部指标，键为指标 key。"""
        rows = self._read(
            f"SELECT {_METRIC_COLS} FROM metrics WHERE run_id = ? ORDER BY id",
            (run_id,),
        )
        return {row["metric_key"]: MetricRow(*row) for row in rows}

    # ---------------------------------------------------------------- 对比

    def create_comparison(
        self,
        project_id: int,
        name: str,
        run_ids: list[int],
        config: dict[str, Any],
    ) -> int:
        """创建对比集并返回主键；项目不存在时抛 MB-5006。"""
        run_ids_json = _dumps([int(item) for item in run_ids], "对比批次列表")
        config_json = _dumps(config, "对比配置")

        def op(conn: sqlite3.Connection) -> int:
            self._require_project(conn, project_id)
            cur = conn.execute(
                "INSERT INTO comparisons(project_id, name, run_ids_json, "
                "config_json, summary_text, created_at) VALUES(?, ?, ?, ?, '', ?)",
                (project_id, name, run_ids_json, config_json, _now()),
            )
            return int(cur.lastrowid or 0)

        return self._submit(op)

    def get_comparison(self, comparison_id: int) -> ComparisonRow | None:
        """按主键取对比集，不存在返回 None。"""
        rows = self._read(
            f"SELECT {_COMPARISON_COLS} FROM comparisons WHERE id = ?",
            (comparison_id,),
        )
        return ComparisonRow(*rows[0]) if rows else None

    def list_comparisons(self, project_id: int) -> list[ComparisonRow]:
        """列出项目下的对比集，最新的在前。"""
        rows = self._read(
            f"SELECT {_COMPARISON_COLS} FROM comparisons "
            "WHERE project_id = ? ORDER BY id DESC",
            (project_id,),
        )
        return [ComparisonRow(*row) for row in rows]

    # ---------------------------------------------------------------- 报告

    def add_report(
        self,
        comparison_id: int,
        kind: str,
        path: Path | str,
        manifest: dict[str, Any],
    ) -> int:
        """登记一份报告产物并返回主键。

        Args:
            comparison_id: 报告所属对比集。
            kind: 产物类型，html/xlsx/png/zip。
            path: 产物文件路径。
            manifest: 复现清单。

        Returns:
            报告记录主键。

        Raises:
            MBError: 对比集不存在（MB-1005）。
        """
        manifest_json = _dumps(manifest, "复现清单", default=str)
        target = str(path)

        def op(conn: sqlite3.Connection) -> int:
            row = conn.execute(
                "SELECT project_id FROM comparisons WHERE id = ?", (comparison_id,)
            ).fetchone()
            if row is None:
                raise MBError(ErrorCode.INVALID_INPUT, "对比集不存在")
            cur = conn.execute(
                "INSERT INTO reports(project_id, comparison_id, kind, path, "
                "manifest_json, created_at) VALUES(?, ?, ?, ?, ?, ?)",
                (row["project_id"], comparison_id, kind, target, manifest_json, _now()),
            )
            return int(cur.lastrowid or 0)

        return self._submit(op)

    def list_reports(
        self, comparison_id: int | None = None, limit: int = 50
    ) -> list[ReportRow]:
        """列出报告记录；给定对比集时只列该对比集。"""
        if comparison_id is None:
            rows = self._read(
                f"SELECT {_REPORT_COLS} FROM reports ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            )
        else:
            rows = self._read(
                f"SELECT {_REPORT_COLS} FROM reports WHERE comparison_id = ? "
                "ORDER BY id DESC LIMIT ?",
                (comparison_id, max(1, int(limit))),
            )
        return [ReportRow(*row) for row in rows]

    # ---------------------------------------------------------------- 任务

    def upsert_job(self, job: JobRecord) -> None:
        """插入或更新任务快照；写入失败抛 MB-4004。"""
        payload_json = _dumps(job.payload, "任务载荷", default=str)
        self._write(
            "INSERT INTO jobs(id, kind, status, progress, stage, message, "
            "payload_json, created_at, finished_at, duration_ms) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET kind = excluded.kind, "
            "status = excluded.status, progress = excluded.progress, "
            "stage = excluded.stage, message = excluded.message, "
            "payload_json = excluded.payload_json, "
            "finished_at = excluded.finished_at, "
            "duration_ms = excluded.duration_ms",
            (
                job.id,
                str(job.kind),
                str(job.status),
                float(job.progress),
                job.stage,
                job.message,
                payload_json,
                _dt_str(job.created_at),
                _dt_str(job.finished_at),
                int(job.duration_ms),
            ),
        )

    def get_job(self, job_id: str) -> JobRow | None:
        """按任务 id 取任务记录，不存在返回 None。"""
        rows = self._read(f"SELECT {_JOB_COLS} FROM jobs WHERE id = ?", (job_id,))
        return JobRow(*rows[0]) if rows else None

    # ---------------------------------------------------------------- 删除

    def delete_run(self, run_id: int) -> None:
        """在同一事务内删除批次及其全部指标；批次不存在抛 MB-1005。"""

        def op(conn: sqlite3.Connection) -> None:
            cur = conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
            if cur.rowcount == 0:
                raise MBError(ErrorCode.INVALID_INPUT, "批次不存在")
            conn.execute("DELETE FROM metrics WHERE run_id = ?", (run_id,))

        self._submit(op)

    # ---------------------------------------------------------------- 生命周期

    def close(self) -> None:
        """停止 writer 线程并关闭所有已登记的读连接；可重复调用。"""
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            self._queue.put(None)
        self._writer.join(timeout=5.0)
        with self._read_lock:
            conns = list(self._read_conns)
            self._read_conns.clear()
        for conn in conns:
            with contextlib.suppress(sqlite3.Error):
                conn.close()

    def shutdown(self) -> None:
        """``close()`` 的别名，供应用退出时调用。"""
        self.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


# ------------------------------------------------------------------ 行映射

_DATASET_COLS = (
    "id, project_id, role, model_label, file_name, sha256, encoding, "
    "n_rows, n_valid, n_unique, imported_at, notes"
)
_RUN_COLS = (
    "id, project_id, dataset_id, model_label, pipeline_id, seed, status, "
    "started_at, finished_at, duration_ms, error, config_json"
)
_METRIC_COLS = (
    "id, run_id, metric_key, metric_version, value, ci_low, ci_high, n_eff, "
    "params_json, note, created_at"
)
_COMPARISON_COLS = (
    "id, project_id, name, run_ids_json, config_json, summary_text, created_at"
)
_REPORT_COLS = "id, project_id, comparison_id, kind, path, manifest_json, created_at"
_JOB_COLS = (
    "id, kind, status, progress, stage, message, payload_json, created_at, "
    "finished_at, duration_ms"
)


def _dataset_row(row: sqlite3.Row) -> DatasetRow:
    try:
        role = DatasetRole(row["role"])
    except ValueError:
        role = DatasetRole.GENERATED
    return DatasetRow(
        id=row["id"],
        project_id=row["project_id"],
        role=role,
        model_label=row["model_label"],
        file_name=row["file_name"],
        sha256=row["sha256"],
        encoding=row["encoding"],
        n_rows=row["n_rows"],
        n_valid=row["n_valid"],
        n_unique=row["n_unique"],
        imported_at=row["imported_at"],
        notes=row["notes"],
    )
