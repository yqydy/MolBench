"""把解析结果装配成指标上下文（含参考集包）。

依赖 rdkit / numpy。这是「记录 → 分子 → 指纹 → 参考集统计」的唯一入口，
能力层只调它，避免每个指标各建一遍。
"""

from __future__ import annotations

from collections import Counter

import numpy as np
from rdkit import Chem

from molbench.core.chem.descriptors import (
    brics_fragments,
    murcko_scaffold,
    physical_properties,
)
from molbench.core.chem.fingerprint import (
    FingerprintSpec,
    build_matrix,
    sample_indices,
)
from molbench.core.chem.standardize import Pipeline, canonical_smiles
from molbench.core.metrics.base import MetricContext, ReferencePack
from molbench.core.types import ProgressFn, Record, noop_progress

DIST_KEYS = ("mw", "logp", "tpsa")


def _to_molecules(
    records: tuple[Record, ...], pipeline: Pipeline, progress: ProgressFn
) -> tuple[list[Chem.Mol], list[str]]:
    mols: list[Chem.Mol] = []
    canonical: list[str] = []
    total = max(sum(1 for r in records if r.ok), 1)
    done = 0
    for rec in records:
        if not rec.ok or not rec.smiles:
            continue
        mol = Chem.MolFromSmiles(rec.smiles)
        if mol is None:
            continue
        smi = canonical_smiles(mol, pipeline)
        if not smi:
            continue
        mols.append(Chem.MolFromSmiles(smi))
        canonical.append(smi)
        done += 1
        if done % 1000 == 0:
            progress("标准化", done / total)
    progress("标准化", 1.0)
    return mols, canonical


def build_reference(
    records: tuple[Record, ...],
    pipeline: Pipeline,
    spec: FingerprintSpec,
    *,
    sample_max: int = 20000,
    seed: int = 42,
    progress: ProgressFn = noop_progress,
) -> ReferencePack:
    """构建参考集包：规范化集合、骨架、指纹、片段与物化属性统计。"""
    mols, canonical = _to_molecules(records, pipeline, progress)
    fp = build_matrix(mols, spec) if mols else None

    sampled_n = 0
    fp_sampled = None
    if fp is not None and fp.shape[0]:
        idx = sample_indices(fp.shape[0], sample_max, seed)
        fp_sampled = fp[idx]
        sampled_n = int(idx.size)

    frag_counts: Counter[str] = Counter()
    scaffold_counts: Counter[str] = Counter()
    for smi in canonical:
        frag_counts.update(brics_fragments(smi))
        scaf = murcko_scaffold(smi)
        if scaf:
            scaffold_counts[scaf] += 1

    props: dict[str, list[float]] = {k: [] for k in DIST_KEYS}
    for smi in canonical:
        p = physical_properties(smi)
        if not p:
            continue
        for key in DIST_KEYS:
            props[key].append(p[key])

    return ReferencePack(
        canonical=frozenset(canonical),
        scaffolds=frozenset(scaffold_counts),
        fp=fp,
        fp_sampled=fp_sampled,
        smiles=tuple(canonical),
        props={k: np.asarray(v, dtype=np.float64) for k, v in props.items() if v},
        frag_counts=dict(frag_counts),
        scaffold_counts=dict(scaffold_counts),
        n=len(canonical),
        sampled_n=sampled_n,
        sample_seed=seed,
    )


def build_context(
    records: tuple[Record, ...],
    pipeline: Pipeline,
    spec: FingerprintSpec,
    *,
    params: dict | None = None,
    reference: ReferencePack | None = None,
    n_total: int | None = None,
    n_blank: int = 0,
    seed: int = 42,
    progress: ProgressFn = noop_progress,
    with_fingerprints: bool = True,
) -> MetricContext:
    """装配一次计算所需的全部输入。"""
    mols, canonical = _to_molecules(records, pipeline, progress)
    fp = build_matrix(mols, spec) if (with_fingerprints and mols) else None
    return MetricContext(
        mols=tuple(mols),
        canonical=tuple(canonical),
        fp=fp,
        reference=reference,
        params=dict(params or {}),
        rng=np.random.default_rng(seed),
        progress=progress,
        n_total=n_total if n_total is not None else len(records),
        n_blank=n_blank,
    )
