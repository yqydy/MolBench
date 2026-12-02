"""结构警示：PAINS 命中率（越低越好）。"""

from __future__ import annotations

from molbench.core.chem.descriptors import pains_hits
from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue


class PainsMetric:
    SPEC = MetricSpec(
        key="pains",
        name_zh="PAINS 命中率",
        name_en="PAINS Hit Rate",
        formula="命中至少一个 PAINS 结构的分子比例",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        direction="lower",
        refs=(),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        n = ctx.n
        if n == 0:
            return make_value(self.SPEC, None, note="无有效分子")
        hits = sum(1 for smi in ctx.canonical if pains_hits(smi) > 0)
        return make_value(self.SPEC, hits / n, n_eff=n)
