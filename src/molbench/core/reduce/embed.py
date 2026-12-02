"""化学空间降维：UMAP / t-SNE / PCA。

依赖 numpy / scikit-learn / umap-learn（惰性导入）。对应 02 §3.7。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MIN_UMAP_SAMPLES = 50


@dataclass(frozen=True)
class EmbedSpec:
    method: str = "umap"
    n_neighbors: int = 15
    min_dist: float = 0.1
    perplexity: float = 30.0
    seed: int = 42

    def key(self) -> str:
        return (
            f"{self.method}:{self.n_neighbors}:{self.min_dist:.3f}:"
            f"{self.perplexity:.1f}:{self.seed}"
        )


def _pca(matrix: np.ndarray, seed: int) -> np.ndarray:
    from sklearn.decomposition import PCA

    n_components = min(2, matrix.shape[0], matrix.shape[1])
    model = PCA(n_components=n_components, random_state=seed)
    coords = model.fit_transform(matrix)
    if coords.shape[1] < 2:
        coords = np.hstack([coords, np.zeros((coords.shape[0], 2 - coords.shape[1]))])
    return coords.astype(np.float32)


def _tsne(matrix: np.ndarray, spec: EmbedSpec) -> np.ndarray:
    from sklearn.decomposition import PCA
    from sklearn.manifold import TSNE

    n = matrix.shape[0]
    pre = PCA(n_components=min(50, n, matrix.shape[1]), random_state=spec.seed)
    reduced = pre.fit_transform(matrix)
    perplexity = min(spec.perplexity, max(2.0, (n - 1) / 3.0))
    model = TSNE(
        n_components=2,
        perplexity=perplexity,
        random_state=spec.seed,
        init="pca",
        learning_rate="auto",
    )
    return model.fit_transform(reduced).astype(np.float32)


def _umap(matrix: np.ndarray, spec: EmbedSpec) -> np.ndarray:
    import umap

    n = matrix.shape[0]
    n_neighbors = min(spec.n_neighbors, max(2, n - 1))
    model = umap.UMAP(
        n_components=2,
        n_neighbors=n_neighbors,
        min_dist=spec.min_dist,
        random_state=spec.seed,
        init="spectral",
    )
    return model.fit_transform(matrix).astype(np.float32)


def embed(matrix: np.ndarray, spec: EmbedSpec | None = None) -> np.ndarray:
    """把指纹矩阵降到二维，返回 (n, 2) float32。

    n < 2 返回全零；n < 50 时 UMAP 自动回退 PCA 并在坐标上保持一致。
    """
    spec = spec or EmbedSpec()
    if matrix is None or matrix.shape[0] == 0:
        return np.zeros((0, 2), dtype=np.float32)
    if matrix.shape[0] == 1:
        return np.zeros((1, 2), dtype=np.float32)
    data = np.ascontiguousarray(matrix, dtype=np.float32)
    try:
        if spec.method == "pca":
            return _pca(data, spec.seed)
        if spec.method == "tsne":
            return _tsne(data, spec)
        if data.shape[0] < MIN_UMAP_SAMPLES:
            return _pca(data, spec.seed)
        return _umap(data, spec)
    except Exception:  # noqa: BLE001 - 降维失败降级 PCA，不阻断流程
        return _pca(data, spec.seed)


def thin_points(
    coords: np.ndarray, max_points: int = 20000
) -> tuple[np.ndarray, int, bool]:
    """抽稀渲染；返回 (保留坐标, 原始点数, 是否抽稀)。"""
    n = coords.shape[0]
    if n <= max_points or max_points <= 0:
        return coords, n, False
    step = int(np.ceil(n / max_points))
    return coords[::step], n, True
