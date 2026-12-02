"""与参考集的相似度类指标：SNN、片段相似度（Frag）、骨架相似度（Scaf）。

口径见 01 §5.3：三者都以参考集为基准，参考集超限时抽样并在 note 中声明。
"""

from __future__ import annotations

from collections import Counter
from math import sqrt

import numpy as np

from molbench.core.chem.descriptors import murcko_scaffold
from molbench.core.chem.fingerprint import nearest_neighbors
from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue


def cosine_counts(a: Counter, b: Counter) -> float:
    """两个频次向量的余弦相似度。"""
    if not a or not b:
        return 0.0
    keys = set(a) | set(b)
    dot = sum(a.get(k, 0) * b.get(k, 0) for k in keys)
    na = sqrt(sum(v * v for v in a.values()))
    nb = sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return float(dot / (na * nb))


class SnnMetric:
    SPEC = MetricSpec(
        key="snn",
        name_zh="最近邻相似度",
        name_en="SNN",
        formula="对参考集最大 Tanimoto 相似度的均值",
        denominator="有效分子数",
        requires=frozenset({"fingerprints", "reference"}),
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        ref_fp = ref.fp_sampled if ref.fp_sampled is not None else ref.fp
        if ctx.fp is None or ref_fp is None or ctx.fp.shape[0] == 0 or ref_fp.shape[0] == 0:
            return make_value(self.SPEC, None, note="缺少指纹或参考集")
        sims, _ = nearest_neighbors(ctx.fp, ref_fp, k=1)
        note = None
        if ref.sampled_n and ref.sampled_n < ref.n:
            note = f"参考集抽样 {ref.sampled_n}/{ref.n}"
        return make_value(self.SPEC, float(np.mean(sims[:, 0])), n_eff=ctx.n, note=note)


class FragMetric:
    SPEC = MetricSpec(
        key="frag",
        name_zh="片段相似度",
        name_en="Frag",
        formula="BRICS 片段频次向量的余弦相似度",
        denominator="—（相似度，无分母）",
        requires=frozenset({"canonical", "reference"}),
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        if not ref.frag_counts:
            return make_value(self.SPEC, None, note="参考集缺少片段统计")
        from molbench.core.chem.descriptors import brics_fragments

        counter: Counter = Counter()
        for smi in ctx.canonical:
            counter.update(brics_fragments(smi))
        if not counter:
            return make_value(self.SPEC, None, note="生成集无可比片段")
        return make_value(self.SPEC, cosine_counts(counter, Counter(ref.frag_counts)),
                          n_eff=ctx.n)


class ScafMetric:
    SPEC = MetricSpec(
        key="scaf",
        name_zh="骨架相似度",
        name_en="Scaf",
        formula="Murcko 骨架频次向量的余弦相似度",
        denominator="—（相似度，无分母）",
        requires=frozenset({"canonical", "reference"}),
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        if not ref.scaffold_counts:
            return make_value(self.SPEC, None, note="参考集缺少骨架统计")
        counter: Counter = Counter(s for s in (murcko_scaffold(x) for x in ctx.canonical) if s)
        if not counter:
            return make_value(self.SPEC, None, note="生成集无有效骨架")
        return make_value(self.SPEC, cosine_counts(counter, Counter(ref.scaffold_counts)),
                          n_eff=ctx.n)
