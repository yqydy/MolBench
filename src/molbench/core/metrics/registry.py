"""指标注册表：契约校验、可用性判定、按阶段编排与失败隔离。

依赖 base / types。对应 02 §3.4。
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from molbench.core.errors import ErrorCode, MBError
from molbench.core.metrics.base import (
    KNOWN_REQUIRES,
    REQUIRE_LABELS,
    Metric,
    MetricContext,
)
from molbench.core.types import MetricSpec, MetricValue, ProgressFn

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")

# 执行顺序：与 02 §3.4 的 S2/S3/S4 阶段一致
STAGE_OF: dict[str, str] = {
    "validity": "S2_basic",
    "uniqueness": "S2_basic",
    "duplicate_rate": "S2_basic",
    "lipinski": "S2_basic",
    "pains": "S2_basic",
    "qed": "S2_basic",
    "sa": "S2_basic",
    "novelty": "S3_similarity",
    "scaffold_novelty": "S3_similarity",
    "intdiv1": "S3_similarity",
    "intdiv2": "S3_similarity",
    "unique_scaffold": "S3_similarity",
    "snn": "S3_similarity",
    "frag": "S3_similarity",
    "scaf": "S3_similarity",
    "kl": "S3_similarity",
    "wasserstein": "S3_similarity",
    "fcd": "S4_fcd",
}


class MetricRegistry:
    """指标注册与执行。启动时校验契约，宁可不启动也不出错数。"""

    def __init__(self) -> None:
        self._items: dict[str, Metric] = {}

    # ---- 注册与校验 -------------------------------------------------
    def register(self, metric: Metric) -> None:
        spec = metric.SPEC
        self._validate(spec)
        if spec.key in self._items:
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION, f"指标 key 重复：{spec.key}"
            )
        self._items[spec.key] = metric

    def register_all(self, metrics: Iterable[Metric]) -> None:
        for m in metrics:
            self.register(m)

    def _validate(self, spec: MetricSpec) -> None:
        missing = [f for f in MetricSpec.REQUIRED_FIELDS if not getattr(spec, f, None)]
        if missing:
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION,
                f"指标 {spec.key} 契约缺字段：{','.join(missing)}",
            )
        if not _VERSION_RE.match(spec.version):
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION, f"指标 {spec.key} 版本号不合法"
            )
        unknown = set(spec.requires) - KNOWN_REQUIRES
        if unknown:
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION,
                f"指标 {spec.key} 依赖未知标记：{','.join(sorted(unknown))}",
            )
        if spec.direction not in ("higher", "lower"):
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION, f"指标 {spec.key} direction 不合法"
            )

    # ---- 查询 -------------------------------------------------------
    def get(self, key: str) -> Metric:
        try:
            return self._items[key]
        except KeyError as exc:
            raise MBError(ErrorCode.CONTRACT_VIOLATION, f"未知指标：{key}") from exc

    def keys(self) -> list[str]:
        return list(self._items)

    def specs(self) -> list[MetricSpec]:
        return [m.SPEC for m in self._items.values()]

    def spec(self, key: str) -> MetricSpec:
        return self.get(key).SPEC

    def available(
        self, have: set[str], enabled: Iterable[str] | None = None
    ) -> tuple[list[str], dict[str, str]]:
        """按可用数据判定指标可用性，返回 (可用列表, {不可用: 原因})。"""
        available: list[str] = []
        disabled: dict[str, str] = {}
        for key in enabled or self._items:
            metric = self._items.get(key)
            if metric is None:
                disabled[key] = "指标不存在"
                continue
            lacking = [r for r in metric.SPEC.requires if r not in have]
            if lacking:
                disabled[key] = "需要" + "、".join(REQUIRE_LABELS.get(r, r) for r in lacking)
            else:
                available.append(key)
        return available, disabled

    # ---- 执行 -------------------------------------------------------
    def run(
        self,
        keys: Iterable[str],
        ctx: MetricContext,
        progress: ProgressFn | None = None,
    ) -> list[MetricValue]:
        """按阶段顺序计算；单指标失败不影响其余（失败隔离）。"""
        ordered = sorted(keys, key=lambda k: (STAGE_OF.get(k, "S3_similarity"), k))
        values: list[MetricValue] = []
        total = max(len(ordered), 1)
        for idx, key in enumerate(ordered, start=1):
            metric = self.get(key)
            try:
                value = metric.compute(ctx)
            except MBError as exc:
                value = MetricValue(
                    key=key,
                    version=metric.SPEC.version,
                    value=None,
                    note=f"计算失败：{exc.message}",
                )
            except Exception as exc:  # noqa: BLE001 - 失败隔离
                value = MetricValue(
                    key=key,
                    version=metric.SPEC.version,
                    value=None,
                    note=f"计算失败：{type(exc).__name__}",
                )
            values.append(value)
            if progress is not None:
                progress(key, idx / total)
        return values


def build_default_registry() -> MetricRegistry:
    """装配全部 18 项指标。"""
    from molbench.core.metrics.diversity import (
        IntDiv1Metric,
        IntDiv2Metric,
        UniqueScaffoldMetric,
    )
    from molbench.core.metrics.fcd import FCDMetric
    from molbench.core.metrics.filters import PainsMetric
    from molbench.core.metrics.novelty import NoveltyMetric, ScaffoldNoveltyMetric
    from molbench.core.metrics.properties import (
        KlMetric,
        LipinskiMetric,
        QedMetric,
        SaMetric,
        WassersteinMetric,
    )
    from molbench.core.metrics.similarity import FragMetric, ScafMetric, SnnMetric
    from molbench.core.metrics.uniqueness import DuplicateRateMetric, UniquenessMetric
    from molbench.core.metrics.validity import ValidityMetric

    registry = MetricRegistry()
    registry.register_all(
        [
            ValidityMetric(),
            UniquenessMetric(),
            DuplicateRateMetric(),
            NoveltyMetric(),
            ScaffoldNoveltyMetric(),
            IntDiv1Metric(),
            IntDiv2Metric(),
            UniqueScaffoldMetric(),
            SnnMetric(),
            FragMetric(),
            ScafMetric(),
            FCDMetric(),
            QedMetric(),
            SaMetric(),
            LipinskiMetric(),
            PainsMetric(),
            KlMetric(),
            WassersteinMetric(),
        ]
    )
    return registry
