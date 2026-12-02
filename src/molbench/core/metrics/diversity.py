"""内部多样性（IntDiv1 / IntDiv2）与骨架统计。

口径：IntDiv = 1 - 平均两两相似度。按参数无放回抽样，抽样是全量均值的无偏估计
（U 统计量），只增大方差，不改变期望。公式见 01 §5.3。
"""

from __future__ import annotations

from collections import Counter

import numpy as np
from rdkit.Chem import rdFingerprintGenerator

from molbench.core.chem.fingerprint import mean_pairwise_similarity, sample_indices
from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue


class IntDiv1Metric:
    SPEC = MetricSpec(
        key="intdiv1",
        name_zh="内部多样性",
        name_en="IntDiv1",
        formula="1 - 平均两两 Tanimoto 相似度",
        denominator="抽样分子对数量",
        requires=frozenset({"fingerprints"}),
        params={"sample": 5000, "seed": 42},
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        if ctx.fp is None or ctx.fp.shape[0] < 2:
            return make_value(self.SPEC, None, note="分子数不足 2")
        sample = int(ctx.params.get("sample", 5000))
        seed = int(ctx.params.get("seed", 42))
        mean, used, total = mean_pairwise_similarity(ctx.fp, sample=sample, seed=seed)
        note = f"抽样 {used}/{total}" if used < total else None
        return make_value(self.SPEC, 1.0 - mean, n_eff=used, note=note)


def _count_matrix(mols: tuple, idx: np.ndarray, nbits: int, radius: int) -> np.ndarray:
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=radius, fpSize=nbits)
    rows = []
    for i in idx:
        fp = gen.GetCountFingerprint(mols[int(i)])
        arr = np.zeros(nbits, dtype=np.float32)
        from rdkit import DataStructs

        DataStructs.ConvertToNumpyArray(fp, arr)
        rows.append(arr)
    return np.vstack(rows) if rows else np.zeros((0, nbits), dtype=np.float32)


def _mean_cosine(mat: np.ndarray, block: int = 1024) -> tuple[float, int]:
    n = mat.shape[0]
    if n < 2:
        return 0.0, 0
    norms = np.linalg.norm(mat, axis=1)
    norms = np.maximum(norms, 1e-9)
    total = 0.0
    for start in range(0, n, block):
        chunk = mat[start : start + block]
        sim = (chunk @ mat.T) / (norms[start : start + block, None] * norms[None, :])
        idx = np.arange(chunk.shape[0])
        sim[idx, start + idx] = 0.0
        total += float(sim.sum())
    pairs = n * (n - 1)
    return total / pairs, pairs


class IntDiv2Metric:
    SPEC = MetricSpec(
        key="intdiv2",
        name_zh="计数向量多样性",
        name_en="IntDiv2",
        formula="1 - 平均两两余弦相似度（计数指纹）",
        denominator="抽样分子对数量",
        requires=frozenset({"valid_mols"}),
        params={"sample": 5000, "seed": 42, "nbits": 2048, "radius": 2},
        direction="higher",
        refs=(),
        default_on=False,
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        n = ctx.n
        if n < 2:
            return make_value(self.SPEC, None, note="分子数不足 2")
        sample = int(ctx.params.get("sample", 5000))
        seed = int(ctx.params.get("seed", 42))
        nbits = int(ctx.params.get("nbits", 2048))
        radius = int(ctx.params.get("radius", 2))
        idx = sample_indices(n, sample, seed)
        mat = _count_matrix(ctx.mols, idx, nbits, radius)
        mean, _pairs = _mean_cosine(mat)
        note = f"抽样 {int(idx.size)}/{n}" if idx.size < n else None
        return make_value(self.SPEC, 1.0 - mean, n_eff=int(idx.size), note=note)


class UniqueScaffoldMetric:
    SPEC = MetricSpec(
        key="unique_scaffold",
        name_zh="骨架多样性",
        name_en="Unique Scaffold",
        formula="唯一 Murcko 骨架数 / 有效分子数",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        direction="higher",
        refs=("bemis1996",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        from molbench.core.chem.descriptors import murcko_scaffold

        n = ctx.n
        if n == 0:
            return make_value(self.SPEC, None, note="无有效分子")
        scaffolds = Counter(murcko_scaffold(smi) for smi in ctx.canonical)
        scaffolds.pop("", None)
        return make_value(self.SPEC, len(scaffolds) / n, n_eff=n)
