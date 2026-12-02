"""成药性与理化分布类指标：QED、SA、Lipinski、KL、Wasserstein。

口径见 01 §5.3。分布类指标比较生成集与参考集的 MW / LogP / TPSA 分布。
"""

from __future__ import annotations

import numpy as np
from scipy.stats import wasserstein_distance

from molbench.core.chem.descriptors import (
    LIPINSKI_LIMITS,
    lipinski_violations,
    physical_properties,
    qed_score,
    sa_score,
)
from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue

DIST_KEYS = ("mw", "logp", "tpsa")


def _props_matrix(smiles: tuple[str, ...]) -> dict[str, np.ndarray] | None:
    buckets: dict[str, list[float]] = {k: [] for k in DIST_KEYS}
    for smi in smiles:
        props = physical_properties(smi)
        if not props:
            continue
        for key in DIST_KEYS:
            buckets[key].append(props[key])
    if not buckets["mw"]:
        return None
    return {k: np.asarray(v, dtype=np.float64) for k, v in buckets.items()}


class QedMetric:
    SPEC = MetricSpec(
        key="qed",
        name_zh="类药性 QED 均值",
        name_en="QED",
        formula="mean(QED)",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        direction="higher",
        refs=(),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        scores = [q for q in (qed_score(s) for s in ctx.canonical) if q is not None]
        if not scores:
            return make_value(self.SPEC, None, note="无法计算 QED")
        return make_value(self.SPEC, float(np.mean(scores)), n_eff=len(scores))


class SaMetric:
    SPEC = MetricSpec(
        key="sa",
        name_zh="合成可及性 SA 均值",
        name_en="SA Score",
        formula="mean(SA Score)",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        direction="lower",
        refs=(),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        scores = [s for s in (sa_score(x) for x in ctx.canonical) if s is not None]
        if not scores:
            return make_value(self.SPEC, None, note="SA 计算组件不可用")
        return make_value(self.SPEC, float(np.mean(scores)), n_eff=len(scores))


class LipinskiMetric:
    SPEC = MetricSpec(
        key="lipinski",
        name_zh="Lipinski 通过率",
        name_en="Lipinski Pass Rate",
        formula="违反项数为 0 的分子比例",
        denominator="有效分子数",
        requires=frozenset({"canonical"}),
        params=LIPINSKI_LIMITS,
        direction="higher",
        refs=(),
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        total = 0
        passed = 0
        for smi in ctx.canonical:
            props = physical_properties(smi)
            if props is None:
                continue
            total += 1
            if lipinski_violations(props) == 0:
                passed += 1
        if total == 0:
            return make_value(self.SPEC, None, note="无法计算理化性质")
        return make_value(self.SPEC, passed / total, n_eff=total)


def _binned_kl(p: np.ndarray, q: np.ndarray, bins: int = 50, eps: float = 1e-6) -> float:
    """合并分位数定箱后计算 KL(P‖Q)，带拉普拉斯平滑。"""
    edges = np.quantile(np.concatenate([p, q]), np.linspace(0, 1, bins + 1))
    edges = np.unique(edges)
    if edges.size < 2:
        return 0.0
    ph, _ = np.histogram(p, bins=edges)
    qh, _ = np.histogram(q, bins=edges)
    pn = ph / max(ph.sum(), 1) + eps
    qn = qh / max(qh.sum(), 1) + eps
    return float(np.sum(pn * np.log(pn / qn)))


class KlMetric:
    SPEC = MetricSpec(
        key="kl",
        name_zh="理化分布 KL 散度",
        name_en="Property KL",
        formula="mean_b KL(生成集_b ‖ 参考集_b)",
        denominator="分箱数（50）",
        requires=frozenset({"canonical", "reference"}),
        params={"bins": 50, "keys": list(DIST_KEYS)},
        direction="lower",
        refs=(),
        default_on=False,
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        if not ref.props:
            return make_value(self.SPEC, None, note="参考集缺少理化属性")
        gen = _props_matrix(ctx.canonical)
        if gen is None:
            return make_value(self.SPEC, None, note="生成集无法计算理化属性")
        bins = int(ctx.params.get("bins", 50))
        values = [
            _binned_kl(gen[k], ref.props[k], bins)
            for k in DIST_KEYS
            if k in ref.props and gen.get(k) is not None
        ]
        if not values:
            return make_value(self.SPEC, None, note="无可用分布")
        return make_value(self.SPEC, float(np.mean(values)), n_eff=ctx.n)


class WassersteinMetric:
    SPEC = MetricSpec(
        key="wasserstein",
        name_zh="理化分布 Wasserstein 距离",
        name_en="Property W1",
        formula="mean_b W1(生成集_b, 参考集_b)",
        denominator="属性维度数（3）",
        requires=frozenset({"canonical", "reference"}),
        params={"keys": list(DIST_KEYS)},
        direction="lower",
        refs=(),
        default_on=False,
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        if not ref.props:
            return make_value(self.SPEC, None, note="参考集缺少理化属性")
        gen = _props_matrix(ctx.canonical)
        if gen is None:
            return make_value(self.SPEC, None, note="生成集无法计算理化属性")
        values = [
            float(wasserstein_distance(gen[k], ref.props[k]))
            for k in DIST_KEYS
            if k in ref.props and gen.get(k) is not None
        ]
        if not values:
            return make_value(self.SPEC, None, note="无可用分布")
        return make_value(self.SPEC, float(np.mean(values)), n_eff=ctx.n)
