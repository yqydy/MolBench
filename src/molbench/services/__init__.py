"""services 包 —— 基础设施入口。

职责：聚合档案库、缓存与任务池的稳定导出。
依赖：services.store / services.cache / services.jobs（不加载 rdkit、dash）。
章节：02 §2.3、04 §4。
"""

from molbench.services.cache import (
    Cache,
    CacheStats,
    dataset_key,
    embed_key,
    fp_key,
    make_key,
    metric_key,
    ref_key,
    report_key,
)
from molbench.services.jobs import (
    TERMINAL_STATUSES,
    JobContext,
    JobManager,
    JobSnapshot,
    JobStatus,
)
from molbench.services.store import (
    ComparisonRow,
    DatasetRow,
    JobRow,
    MetricRow,
    ProjectRow,
    ReportRow,
    RunRow,
    Store,
)

__all__ = [
    "Cache",
    "CacheStats",
    "ComparisonRow",
    "DatasetRow",
    "JobContext",
    "JobManager",
    "JobRow",
    "JobSnapshot",
    "JobStatus",
    "MetricRow",
    "ProjectRow",
    "ReportRow",
    "RunRow",
    "Store",
    "TERMINAL_STATUSES",
    "dataset_key",
    "embed_key",
    "fp_key",
    "make_key",
    "metric_key",
    "ref_key",
    "report_key",
]
