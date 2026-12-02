"""新颖性（Novelty）与骨架新颖性（Scaffold Novelty）。

口径：不在参考集中的有效分子比例；骨架维度同理。规范化比对是前提——
``C1=CC=CC=C1`` 与 ``c1ccccc1`` 必须视为同一分子（评审与用例 TC-MET-02-C）。
"""

from __future__ import annotations

from molbench.core.chem.descriptors import murcko_scaffold
from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue


class NoveltyMetric:
    SPEC = MetricSpec(
        key="novelty",
        name_zh="新颖性",
        name_en="Novelty",
        formula="不在参考集中的有效分子数 / 有效分子数",
        denominator="有效分子数",
        requires=frozenset({"canonical", "reference"}),
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        n = ctx.n
        if n == 0:
            return make_value(self.SPEC, None, note="无有效分子")
        ref = ctx.require_reference()
        novel = sum(1 for smi in ctx.canonical if smi not in ref.canonical)
        note = None
        if ref.sampled_n and ref.sampled_n < ref.n:
            note = f"参考集抽样 {ref.sampled_n}/{ref.n}"
        return make_value(self.SPEC, novel / n, n_eff=n, note=note)


class ScaffoldNoveltyMetric:
    SPEC = MetricSpec(
        key="scaffold_novelty",
        name_zh="骨架新颖性",
        name_en="Scaffold Novelty",
        formula="新 Murcko 骨架数 / 生成集唯一骨架数",
        denominator="生成集唯一骨架数",
        requires=frozenset({"canonical", "reference"}),
        direction="higher",
        refs=(),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        scaffolds = {murcko_scaffold(smi) for smi in ctx.canonical}
        scaffolds.discard("")
        if not scaffolds:
            return make_value(self.SPEC, None, note="无有效骨架")
        novel = sum(1 for s in scaffolds if s not in ref.scaffolds)
        return make_value(self.SPEC, novel / len(scaffolds), n_eff=len(scaffolds))
