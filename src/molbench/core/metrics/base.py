"""指标框架的公共契约：上下文、参考集包、Metric 协议。

依赖 numpy 与 rdkit 类型（仅类型标注层面）。对应 02 §3.4。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import numpy as np
from rdkit import Chem

from molbench.core.types import MetricSpec, MetricValue, ProgressFn

KNOWN_REQUIRES = frozenset(
    {"valid_mols", "canonical", "fingerprints", "reference", "chemnet"}
)

REQUIRE_LABELS: dict[str, str] = {
    "valid_mols": "有效分子",
    "canonical": "规范化分子",
    "fingerprints": "分子指纹",
    "reference": "参考集",
    "chemnet": "FCD 权重",
}


@dataclass(frozen=True)
class ReferencePack:
    """参考集的只读视图，避免每个指标重复构建。"""

    canonical: frozenset[str]
    scaffolds: frozenset[str]
    fp: np.ndarray | None = None
    fp_sampled: np.ndarray | None = None
    chemnet_emb: np.ndarray | None = None
    smiles: tuple[str, ...] = ()
    props: dict[str, np.ndarray] | None = None
    frag_counts: dict[str, int] | None = None
    scaffold_counts: dict[str, int] | None = None
    n: int = 0
    sampled_n: int = 0
    sample_seed: int = 42


@dataclass(frozen=True)
class MetricContext:
    """一次指标计算所需的全部输入。"""

    mols: tuple[Chem.Mol, ...]
    canonical: tuple[str, ...]
    fp: np.ndarray | None
    reference: ReferencePack | None
    params: dict[str, Any]
    rng: np.random.Generator
    progress: ProgressFn
    n_total: int = 0
    n_blank: int = 0

    @property
    def n(self) -> int:
        return len(self.canonical)

    def require_reference(self) -> ReferencePack:
        if self.reference is None:
            raise ValueError("reference_missing")
        return self.reference


@runtime_checkable
class Metric(Protocol):
    """指标实现协议。"""

    SPEC: MetricSpec

    def compute(self, ctx: MetricContext) -> MetricValue: ...


def make_value(
    spec: MetricSpec,
    value: float | None,
    *,
    n_eff: int = 0,
    note: str | None = None,
) -> MetricValue:
    return MetricValue(
        key=spec.key, version=spec.version, value=value, n_eff=n_eff, note=note
    )
