"""有效率（Validity）。

口径：可解析分子数 / 输入总行数（含空行，除非调用方按 ignore_blank 调整分母）。
公式见 01 §5.3。
"""

from __future__ import annotations

from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue


class ValidityMetric:
    SPEC = MetricSpec(
        key="validity",
        name_zh="有效率",
        name_en="Validity",
        formula="可解析分子数 / 输入总行数",
        denominator="输入总行数（含空行，可配置忽略）",
        requires=frozenset({"valid_mols"}),
        params={"ignore_blank": False},
        direction="higher",
        refs=("moses2020",),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        total = ctx.n_total or ctx.n
        if total == 0:
            return make_value(self.SPEC, None, n_eff=0, note="输入为空")
        return make_value(self.SPEC, ctx.n / total, n_eff=total)
