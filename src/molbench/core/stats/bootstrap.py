"""百分位 Bootstrap 置信区间。

对应 02 §3.8：重采样用固定种子，可逐位复现。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

StatFn = Callable[[np.ndarray], float]


def bootstrap_ci(
    sample: Sequence[float] | np.ndarray,
    stat: StatFn | None = None,
    *,
    b: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float] | None:
    """对样本统计量做百分位 Bootstrap，返回 (下界, 上界)。

    Args:
        sample: 观测样本（一维）。
        stat: 统计量函数，默认均值。
        b: 重采样次数。
        alpha: 显著性水平，区间为 1-alpha。
        seed: 随机种子。

    Returns:
        (lo, hi)；样本过少或重采样全部退化时返回 None。
    """
    arr = np.asarray(sample, dtype=np.float64)
    if arr.size < 2:
        return None
    fn = stat or (lambda x: float(np.mean(x)))
    rng = np.random.default_rng(seed)
    n = arr.size
    values = np.empty(b, dtype=np.float64)
    good = 0
    for _i in range(b):
        idx = rng.integers(0, n, size=n)
        try:
            v = fn(arr[idx])
        except Exception:  # noqa: BLE001
            continue
        if np.isfinite(v):
            values[good] = v
            good += 1
    if good < max(10, int(0.9 * b)):
        return None
    values = values[:good]
    lo, hi = np.quantile(values, [alpha / 2.0, 1.0 - alpha / 2.0])
    return float(lo), float(hi)


def diff_ci(
    a: Sequence[float] | np.ndarray,
    b: Sequence[float] | np.ndarray,
    stat: StatFn | None = None,
    *,
    b_resample: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float, float]:
    """两组独立样本的差值及其置信区间，返回 (delta, lo, hi)。"""
    arr_a = np.asarray(a, dtype=np.float64)
    arr_b = np.asarray(b, dtype=np.float64)
    fn = stat or (lambda x: float(np.mean(x)))
    delta = float(fn(arr_a) - fn(arr_b)) if arr_a.size and arr_b.size else 0.0
    if arr_a.size < 2 or arr_b.size < 2:
        return delta, delta, delta
    rng = np.random.default_rng(seed)
    deltas = np.empty(b_resample, dtype=np.float64)
    good = 0
    for _i in range(b_resample):
        ia = rng.integers(0, arr_a.size, size=arr_a.size)
        ib = rng.integers(0, arr_b.size, size=arr_b.size)
        try:
            v = float(fn(arr_a[ia]) - fn(arr_b[ib]))
        except Exception:  # noqa: BLE001
            continue
        if np.isfinite(v):
            deltas[good] = v
            good += 1
    if good < 10:
        return delta, delta, delta
    lo, hi = np.quantile(deltas[:good], [alpha / 2.0, 1.0 - alpha / 2.0])
    return delta, float(lo), float(hi)


def verdict(delta: float, lo: float, hi: float) -> str:
    """把差值区间转成可读结论符号。"""
    if lo > 0:
        return "↑"
    if hi < 0:
        return "↓"
    return "≈"
