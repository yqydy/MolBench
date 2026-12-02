"""多模型显著性比较。

差值区间用各自置信区间的正态近似合成：SE ≈ (hi-lo)/3.92，
Δ 的 SE = sqrt(SE_a² + SE_b²)。这是对逐分子 bootstrap 的工程近似，
在报告口径中注明（见 02 §3.8 的多重比较提示）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Z95 = 1.959963984540054


@dataclass(frozen=True)
class DeltaResult:
    metric: str
    a: int
    b: int
    delta: float
    lo: float
    hi: float
    verdict: str


def _se(ci: tuple[float, float] | None) -> float:
    if not ci:
        return 0.0
    lo, hi = ci
    return max((hi - lo) / (2 * Z95), 0.0)


def compare_values(
    metric: str,
    run_a: int,
    run_b: int,
    value_a: float | None,
    ci_a: tuple[float, float] | None,
    value_b: float | None,
    ci_b: tuple[float, float] | None,
    *,
    direction: str = "higher",
    alpha: float = 0.05,
) -> DeltaResult | None:
    """比较两个批次的同一指标，返回差值与判定；任一值缺失时返回 None。"""
    if value_a is None or value_b is None:
        return None
    delta = value_a - value_b
    se = math.sqrt(_se(ci_a) ** 2 + _se(ci_b) ** 2)
    z = Z95 if abs(alpha - 0.05) < 1e-9 else 1.959963984540054
    lo, hi = delta - z * se, delta + z * se
    if direction == "lower":
        # 越小越好的指标，符号按"改善"方向翻转，便于阅读
        lo_cmp, hi_cmp = -hi, -lo
    else:
        _delta_cmp, lo_cmp, hi_cmp = delta, lo, hi
    if lo_cmp > 0:
        symbol = "↑"
    elif hi_cmp < 0:
        symbol = "↓"
    else:
        symbol = "≈"
    return DeltaResult(metric, run_a, run_b, delta, lo, hi, symbol)


def significance_matrix(
    values: dict[int, dict[str, float | None]],
    cis: dict[int, dict[str, tuple[float, float] | None]],
    run_ids: list[int],
    metrics: list[str],
    directions: dict[str, str] | None = None,
) -> dict[str, dict[tuple[int, int], str]]:
    """返回 {metric: {(a, b): 符号}}，a==b 时为 '≈'。"""
    dirs = directions or {}
    out: dict[str, dict[tuple[int, int], str]] = {m: {} for m in metrics}
    for metric in metrics:
        for a in run_ids:
            for b in run_ids:
                if a == b:
                    out[metric][(a, b)] = "≈"
                    continue
                result = compare_values(
                    metric,
                    a,
                    b,
                    values.get(a, {}).get(metric),
                    cis.get(a, {}).get(metric),
                    values.get(b, {}).get(metric),
                    cis.get(b, {}).get(metric),
                    direction=dirs.get(metric, "higher"),
                )
                out[metric][(a, b)] = result.verdict if result else "—"
    return out


def normalize(values: dict[int, float | None], direction: str = "higher") -> dict[int, float]:
    """把一个指标在各模型间归一化到 [0,1]，并统一为"越大越好"。"""
    items = {k: v for k, v in values.items() if v is not None}
    if not items:
        return {}
    lo, hi = min(items.values()), max(items.values())
    span = hi - lo
    out: dict[int, float] = {}
    for key, val in items.items():
        base = 0.5 if span == 0 else (val - lo) / span
        out[key] = base if direction == "higher" else 1.0 - base
    return out
