"""FCD（Fréchet ChemNet Distance）。

数学部分（Fréchet 距离）在本模块自实现；分子嵌入依赖可选的 ChemNet 权重与
torch，缺任一项时指标降级为 None（错误码 MB-2002 / MB-2004），不影响其余指标。
对应 02 §3.6 的三道守卫。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy import linalg

from molbench.core.metrics.base import MetricContext, make_value
from molbench.core.types import MetricSpec, MetricValue

EMBED_DIM = 128
MIN_SAMPLES = 2 * EMBED_DIM


def _sqrtm_psd(matrix: np.ndarray) -> np.ndarray:
    """半正定矩阵开方；``sqrtm`` 失败时回退特征值分解。"""
    try:
        out = linalg.sqrtm(matrix)
        if np.iscomplexobj(out):
            out = out.real
        if np.all(np.isfinite(out)):
            return out
        raise ValueError("sqrtm returned non-finite values")
    except Exception:  # noqa: BLE001
        vals, vecs = np.linalg.eigh(matrix)
        vals = np.clip(vals, 0.0, None)
        return (vecs * np.sqrt(vals)) @ vecs.T


def frechet_distance(
    mu1: np.ndarray, cov1: np.ndarray, mu2: np.ndarray, cov2: np.ndarray
) -> float:
    """两个高斯分布之间的 Fréchet 距离。

    d² = ‖μ1-μ2‖² + Tr(Σ1 + Σ2 - 2(Σ1^{1/2} Σ2 Σ1^{1/2})^{1/2})
    """
    diff = np.asarray(mu1, dtype=np.float64) - np.asarray(mu2, dtype=np.float64)
    cov1 = np.asarray(cov1, dtype=np.float64)
    cov2 = np.asarray(cov2, dtype=np.float64)
    covmean = _sqrtm_psd(cov1 @ cov2)
    trace = float(np.trace(cov1) + np.trace(cov2) - 2.0 * np.trace(covmean))
    value = float(diff @ diff + trace)
    return max(value, 0.0)


def is_available(weights_path: Path | None) -> tuple[bool, str]:
    """检查 torch 与权重是否可用，返回 (可用, 原因)。"""
    try:
        import torch  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, "未安装 FCD 组件（torch）"
    if weights_path is None or not Path(weights_path).exists():
        return False, "缺少 ChemNet 权重"
    return True, ""


def embed(smiles: tuple[str, ...], weights_path: Path | None) -> np.ndarray | None:
    """调用 ChemNet 产出 128 维嵌入；不可用时返回 None。

    权重需为 TorchScript 模型：输入为 SMILES 列表编码后的张量，输出 (n, 128)。
    """
    ok, _reason = is_available(weights_path)
    if not ok:
        return None
    import torch  # 延迟导入，可选依赖

    try:
        model = torch.jit.load(str(weights_path), map_location="cpu")
        model.eval()
    except Exception:  # noqa: BLE001
        return None
    vocab = {ch: i for i, ch in enumerate(_VOCAB)}
    width = 64
    batch = np.zeros((len(smiles), width), dtype=np.int64)
    for row, smi in enumerate(smiles):
        for col, ch in enumerate(smi[:width]):
            batch[row, col] = vocab.get(ch, 0)
    with torch.no_grad():
        out = model(torch.from_numpy(batch))
    arr = np.asarray(out.detach().cpu().numpy(), dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != EMBED_DIM:
        return None
    return arr


_VOCAB = (
    "#%()+-./0123456789=@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]abcdefghijklmnopqrstuvwxyz"
)


class FCDMetric:
    SPEC = MetricSpec(
        key="fcd",
        name_zh="Fréchet ChemNet 距离",
        name_en="FCD",
        formula="‖μg-μr‖² + Tr(Σg+Σr-2(Σg^½ΣrΣg^½)^½)",
        denominator="—（距离，无分母）",
        requires=frozenset({"chemnet", "reference"}),
        direction="lower",
        refs=("preuer2018",),
        default_on=False,
    )

    def compute(self, ctx: MetricContext) -> MetricValue:
        ref = ctx.require_reference()
        gen_emb = ctx.params.get("gen_emb")
        if ref.chemnet_emb is None:
            return make_value(self.SPEC, None, note="未启用（缺 ChemNet 权重）")
        if gen_emb is None:
            return make_value(self.SPEC, None, note="生成集嵌入不可用")
        gen = np.asarray(gen_emb, dtype=np.float64)
        refm = np.asarray(ref.chemnet_emb, dtype=np.float64)
        if gen.shape[0] < MIN_SAMPLES or refm.shape[0] < MIN_SAMPLES:
            return make_value(
                self.SPEC,
                None,
                note=f"样本量不足以估计 {2 * EMBED_DIM} 维协方差",
            )
        mu_g, mu_r = gen.mean(axis=0), refm.mean(axis=0)
        cov_g = np.cov(gen, rowvar=False)
        cov_r = np.cov(refm, rowvar=False)
        value = frechet_distance(mu_g, cov_g, mu_r, cov_r)
        note = "样本量偏小，参考意义有限" if gen.shape[0] < 1000 else None
        return make_value(self.SPEC, value, n_eff=int(gen.shape[0]), note=note)
