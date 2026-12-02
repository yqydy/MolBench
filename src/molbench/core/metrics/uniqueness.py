"""唯一性（Uniqueness）与重复率（Duplicate Rate）。

口径：唯一规范化 SMILES 数 / 有效分子数；重复率为其补数。
公式见 01 §5.3。
"""

from __future__ import annotations

from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue


class UniquenessMetric:
    SPEC = MetricSpec(
        key="uniqueness",
        name_zh="唯一性",
        name_en="Uniqueness",
        formula="唯一规范化 SMILES 数 / 有效分子数",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        n = ctx.n
        if n == 0:
            return make_value(self.SPEC, None, note="无有效分子")
        return make_value(self.SPEC, len(set(ctx.canonical)) / n, n_eff=n)


class DuplicateRateMetric:
    SPEC = MetricSpec(
        key="duplicate_rate",
        name_zh="重复率",
        name_en="Duplicate Rate",
        formula="1 - 唯一性",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        direction="lower",
        refs=(),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        n = ctx.n
        if n == 0:
            return make_value(self.SPEC, None, note="无有效分子")
        unique = len(set(ctx.canonical))
        return make_value(self.SPEC, 1.0 - unique / n, n_eff=n)
