"""应用上下文：把配置、档案库、缓存、任务池、指标与能力注册表装配在一起。

CLI 与 Web 共用同一份装配逻辑，避免两套初始化漂移。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from molbench.capabilities import build_capability_registry
from molbench.capabilities.base import CapContext
from molbench.capabilities.registry import CapabilityRegistry
from molbench.config import AppSettings, ensure_dirs
from molbench.core.metrics.registry import MetricRegistry, build_default_registry
from molbench.services.cache import Cache
from molbench.services.jobs import JobManager
from molbench.services.store import Store


@dataclass
class AppContext:
    """一个进程内的全部服务实例。"""

    settings: AppSettings
    store: Store
    cache: Cache
    jobs: JobManager
    metrics: MetricRegistry
    caps: CapabilityRegistry
    cap_ctx: CapContext

    @classmethod
    def build(cls, settings: AppSettings) -> AppContext:
        ensure_dirs(settings)
        store = Store(settings.db_path)
        store.migrate()
        cache = Cache(settings.cache_dir, settings=settings)
        jobs = JobManager(store)
        metrics = build_default_registry()
        caps = build_capability_registry()
        cap_ctx = CapContext(
            settings=settings, store=store, cache=cache, jobs=jobs, metrics=metrics
        )
        cap_ctx.caps = caps  # 供 CAP-JOB-01 递归调用
        return cls(
            settings=settings, store=store, cache=cache, jobs=jobs,
            metrics=metrics, caps=caps, cap_ctx=cap_ctx,
        )

    def close(self) -> None:
        try:
            self.jobs.shutdown(wait=False)
        finally:
            self.cache.close()
            self.store.close()

    def __enter__(self) -> AppContext:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def default_context(home: Path | None = None) -> AppContext:
    """按默认配置构建上下文，便于 CLI 与测试使用。"""
    from molbench.config import load_settings

    settings = load_settings(overrides={"home": home} if home else None)
    return AppContext.build(settings)
