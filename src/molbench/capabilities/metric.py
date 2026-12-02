"""指纹与指标域能力（CAP-FP-01~03、CAP-MET-01~06）。

对应 04 §2.4。一次评测的数据装配集中在 ``_prepare``，避免每个能力重复解析。
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from molbench.capabilities.base import CapContext
from molbench.core.chem.fingerprint import (
    FingerprintSpec,
    nearest_neighbors,
    tanimoto_sum,
)
from molbench.core.chem.parse import parse_dataset
from molbench.core.chem.standardize import Pipeline
from molbench.core.errors import ErrorCode, MBError
from molbench.core.metrics.base import MetricContext
from molbench.core.metrics.context import build_context, build_reference
from molbench.core.types import CapabilitySpec, MetricValue


def _spec(ctx: CapContext) -> FingerprintSpec:
    fp = ctx.settings.fingerprint
    return FingerprintSpec(kind=fp.kind, radius=fp.radius, nbits=fp.nbits)


def _rows(ctx: CapContext, dataset_id: int):
    row = ctx.store.get_dataset(dataset_id)
    if row is None:
        raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{dataset_id}")
    return row


def _prepare(
    ctx: CapContext,
    dataset_id: int,
    reference_id: int | None,
    *,
    params: dict | None = None,
) -> MetricContext:
    row = _rows(ctx, dataset_id)
    pipeline = Pipeline.from_settings(ctx.settings.pipeline)
    spec = _spec(ctx)
    report = parse_dataset(Path(row.path), progress=ctx.progress)

    reference = None
    if reference_id:
        ref_row = _rows(ctx, reference_id)
        ref_report = parse_dataset(Path(ref_row.path), progress=ctx.progress)
        reference = build_reference(
            ref_report.records,
            pipeline,
            spec,
            sample_max=ctx.settings.metrics.reference_sample_max,
            seed=ctx.settings.metrics.seed,
        )
    return build_context(
        report.records,
        pipeline,
        spec,
        params=params or {},
        reference=reference,
        n_total=report.total,
        n_blank=report.n_blank,
        seed=ctx.settings.metrics.seed,
        progress=ctx.progress,
    )


# ---------------------------------------------------------------- 模型
class DatasetReq(BaseModel):
    dataset_id: int
    reference_id: int | None = None


class FpOut(BaseModel):
    n: int
    nbits: int
    density: float


class PairwiseReq(DatasetReq):
    sample: int = Field(5000, ge=2)
    seed: int = 42


class PairwiseOut(BaseModel):
    mean_similarity: float
    pairs: int
    used_sample: int
    n: int


class NeighborReq(DatasetReq):
    index: int = Field(0, ge=0)


class NeighborOut(BaseModel):
    index: int
    neighbor_index: int
    tanimoto: float
    missing: bool = False


class MetricOneReq(DatasetReq):
    key: str
    params: dict = Field(default_factory=dict)


class MetricOneOut(BaseModel):
    key: str
    value: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    n_eff: int = 0
    note: str | None = None
    version: str = "1.0.0"


class MetricGroupReq(DatasetReq):
    project_id: int
    keys: list[str] = Field(default_factory=list)
    save: bool = True
    label: str = ""


class MetricGroupOut(BaseModel):
    run_id: int | None
    metrics: list[MetricOneOut]
    skipped: dict[str, str]


class SaveMetricsReq(BaseModel):
    run_id: int
    metrics: list[MetricOneOut]


class SaveMetricsOut(BaseModel):
    rows: int


class SpecReq(BaseModel):
    key: str


class SpecOut(BaseModel):
    key: str
    name_zh: str
    name_en: str
    formula: str
    denominator: str
    direction: str
    version: str
    requires: list[str]


# ---------------------------------------------------------------- 能力
class BuildFingerprints:
    SPEC = CapabilitySpec(
        id="CAP-FP-01", name="构建指纹矩阵", version="1.0.0",
        input_model=DatasetReq, output_model=FpOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND),),
        side_effects="cache", idempotent=True, test_ids=("TC-FP-01-A",),
    )

    def run(self, req: DatasetReq, ctx: CapContext) -> FpOut:
        mc = _prepare(ctx, req.dataset_id, None)
        fp = mc.fp if mc.fp is not None else np.zeros((0, 2048), dtype=np.uint8)
        density = float(fp.mean()) if fp.size else 0.0
        return FpOut(n=int(fp.shape[0]), nbits=int(fp.shape[1]), density=density)


class PairwiseStats:
    SPEC = CapabilitySpec(
        id="CAP-FP-02", name="两两相似度统计", version="1.0.0",
        input_model=PairwiseReq, output_model=PairwiseOut,
        side_effects="none", idempotent=True, test_ids=("TC-FP-02-A",),
    )

    def run(self, req: PairwiseReq, ctx: CapContext) -> PairwiseOut:
        mc = _prepare(ctx, req.dataset_id, None)
        if mc.fp is None or mc.fp.shape[0] < 2:
            raise MBError(ErrorCode.INVALID_INPUT, "分子数不足 2，无法计算两两相似度")
        total, pairs = tanimoto_sum(mc.fp)
        return PairwiseOut(
            mean_similarity=total / pairs if pairs else 0.0,
            pairs=int(pairs), used_sample=int(mc.fp.shape[0]), n=int(mc.fp.shape[0]),
        )


class NearestNeighbor:
    SPEC = CapabilitySpec(
        id="CAP-FP-03", name="最近邻查询", version="1.0.0",
        input_model=NeighborReq, output_model=NeighborOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND), str(ErrorCode.INVALID_INPUT)),
        side_effects="none", idempotent=True, test_ids=("TC-FP-03-A",),
    )

    def run(self, req: NeighborReq, ctx: CapContext) -> NeighborOut:
        if not req.reference_id:
            raise MBError(ErrorCode.INVALID_INPUT, "最近邻查询需要参考集")
        mc = _prepare(ctx, req.dataset_id, req.reference_id)
        ref = mc.reference
        if mc.fp is None or ref is None or ref.fp is None:
            raise MBError(ErrorCode.INVALID_INPUT, "缺少指纹数据")
        if req.index >= mc.fp.shape[0]:
            raise MBError(ErrorCode.INVALID_INPUT, "分子序号越界")
        sims, idxs = nearest_neighbors(mc.fp[req.index : req.index + 1], ref.fp, k=1)
        return NeighborOut(
            index=req.index, neighbor_index=int(idxs[0, 0]), tanimoto=float(sims[0, 0])
        )


class ListMetrics:
    SPEC = CapabilitySpec(
        id="CAP-MET-01", name="可用指标清单", version="1.0.0",
        input_model=DatasetReq, output_model=MetricGroupOut,
        side_effects="none", idempotent=True, test_ids=("TC-MET-01-A",),
    )

    def run(self, req: DatasetReq, ctx: CapContext) -> MetricGroupOut:
        have = {"valid_mols", "canonical", "fingerprints"}
        if req.reference_id:
            have.add("reference")
        available, disabled = ctx.metrics.available(have)
        metrics = [
            MetricOneOut(key=k, value=None, ci_low=None, ci_high=None, n_eff=0,
                         note="可用", version=ctx.metrics.spec(k).version)
            for k in available
        ]
        return MetricGroupOut(run_id=None, metrics=metrics, skipped=disabled)


def _ci_for(key: str, mc: MetricContext, value: float | None) -> tuple[float | None, float | None]:
    """按指标类型给近似置信区间：比例用 Wilson，均值用正态近似。"""
    if value is None or mc.n < 2:
        return None, None
    n = mc.n
    if key in {"validity", "uniqueness", "novelty", "lipinski", "pains", "duplicate_rate"}:
        k = value * n
        z = 1.959963984540054
        denom = 1 + z * z / n
        centre = (k / n + z * z / (2 * n)) / denom
        half = z * math.sqrt(max(k * (1 - k / n), 0.0) / n + z * z / (4 * n * n)) / denom
        return max(0.0, centre - half), min(1.0, centre + half)
    from molbench.core.chem.descriptors import qed_score, sa_score

    samples: list[float] = []
    if key == "qed":
        samples = [v for v in (qed_score(s) for s in mc.canonical) if v is not None]
    elif key == "sa":
        samples = [v for v in (sa_score(s) for s in mc.canonical) if v is not None]
    if len(samples) >= 2:
        arr = np.asarray(samples, dtype=np.float64)
        se = float(arr.std(ddof=1) / math.sqrt(arr.size))
        return value - 1.96 * se, value + 1.96 * se
    return None, None


def _to_out(value: MetricValue, ci: tuple[float | None, float | None]) -> MetricOneOut:
    return MetricOneOut(
        key=value.key, value=value.value, ci_low=ci[0], ci_high=ci[1],
        n_eff=value.n_eff, note=value.note, version=value.version,
    )


class ComputeMetric:
    SPEC = CapabilitySpec(
        id="CAP-MET-02", name="计算单指标", version="1.0.0",
        input_model=MetricOneReq, output_model=MetricOneOut,
        error_codes=(str(ErrorCode.METRIC_FAILED), str(ErrorCode.DATASET_NOT_FOUND)),
        side_effects="cache", idempotent=True,
        test_ids=("TC-MET-02-A", "TC-MET-02-B", "TC-MET-02-C", "TC-MET-02-D", "TC-MET-02-E"),
    )

    def run(self, req: MetricOneReq, ctx: CapContext) -> MetricOneOut:
        params = dict(req.params)
        params.setdefault("sample", ctx.settings.metrics.intdiv_sample)
        params.setdefault("seed", ctx.settings.metrics.seed)
        mc = _prepare(ctx, req.dataset_id, req.reference_id, params=params)
        metric = ctx.metrics.get(req.key)
        value = metric.compute(mc)
        ci = _ci_for(req.key, mc, value.value)
        return _to_out(value, ci)


class ComputeMetricGroup:
    SPEC = CapabilitySpec(
        id="CAP-MET-03", name="计算指标组", version="1.0.0",
        input_model=MetricGroupReq, output_model=MetricGroupOut,
        error_codes=(str(ErrorCode.METRIC_FAILED), str(ErrorCode.PROJECT_NOT_FOUND)),
        side_effects="db", idempotent=False,
        test_ids=("TC-MET-03-A", "TC-MET-03-B"),
    )

    def run(self, req: MetricGroupReq, ctx: CapContext) -> MetricGroupOut:
        keys = req.keys or list(ctx.settings.metrics.enabled)
        params = {
            "sample": ctx.settings.metrics.intdiv_sample,
            "seed": ctx.settings.metrics.seed,
        }
        mc = _prepare(ctx, req.dataset_id, req.reference_id, params=params)
        have = {"valid_mols", "canonical", "fingerprints"}
        if req.reference_id:
            have.add("reference")
        available, disabled = ctx.metrics.available(have, enabled=keys)
        values = ctx.metrics.run(available, mc, progress=ctx.progress)
        out = [_to_out(v, _ci_for(v.key, mc, v.value)) for v in values]
        for key in disabled:
            out.append(
                MetricOneOut(key=key, value=None, ci_low=None, ci_high=None,
                             n_eff=0, note=disabled[key], version="1.0.0")
            )
        run_id = None
        if req.save:
            run_id = ctx.store.create_run(
                req.project_id, req.dataset_id,
                model_label=req.label or f"run-{req.dataset_id}",
                pipeline_id="", seed=ctx.settings.metrics.seed,
                config={"keys": keys, "reference_id": req.reference_id},
            )
            ctx.store.save_metrics(
                run_id,
                [MetricValue(key=v.key, version=v.version, value=v.value,
                             ci=(v.ci_low, v.ci_high) if v.ci_low is not None else None,
                             n_eff=v.n_eff, note=v.note) for v in out],
            )
            ctx.store.finish_run(run_id, "done")
        return MetricGroupOut(run_id=run_id, metrics=out, skipped=disabled)


class SaveMetrics:
    SPEC = CapabilitySpec(
        id="CAP-MET-05", name="指标结果落库", version="1.0.0",
        input_model=SaveMetricsReq, output_model=SaveMetricsOut,
        error_codes=(str(ErrorCode.DB_WRITE_FAILED),),
        side_effects="db", idempotent=False, test_ids=("TC-MET-05-A",),
    )

    def run(self, req: SaveMetricsReq, ctx: CapContext) -> SaveMetricsOut:
        values = [
            MetricValue(
                key=m.key, version=m.version, value=m.value,
                ci=(m.ci_low, m.ci_high) if m.ci_low is not None else None,
                n_eff=m.n_eff, note=m.note,
            )
            for m in req.metrics
        ]
        ctx.store.save_metrics(req.run_id, values)
        return SaveMetricsOut(rows=len(values))


class MetricSpecQuery:
    SPEC = CapabilitySpec(
        id="CAP-MET-06", name="指标口径查询", version="1.0.0",
        input_model=SpecReq, output_model=SpecOut,
        error_codes=(str(ErrorCode.CONTRACT_VIOLATION),),
        side_effects="none", idempotent=True, test_ids=("TC-MET-06-A",),
    )

    def run(self, req: SpecReq, ctx: CapContext) -> SpecOut:
        spec = ctx.metrics.spec(req.key)
        return SpecOut(
            key=spec.key, name_zh=spec.name_zh, name_en=spec.name_en,
            formula=spec.formula, denominator=spec.denominator,
            direction=spec.direction, version=spec.version,
            requires=sorted(spec.requires),
        )


class EstimateCI:
    SPEC = CapabilitySpec(
        id="CAP-MET-04", name="估计置信区间", version="1.0.0",
        input_model=MetricOneReq, output_model=MetricOneOut,
        side_effects="none", idempotent=True, test_ids=("TC-MET-04-A",),
    )

    def run(self, req: MetricOneReq, ctx: CapContext) -> MetricOneOut:
        computed = ComputeMetric().run(req, ctx)
        return computed
