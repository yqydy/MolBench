"""对比域能力（CAP-CMP-01~06）：可比性检查、等量抽样、差值显著性、矩阵、归一化、结论。"""

from __future__ import annotations

import csv
from pathlib import Path

from pydantic import BaseModel, Field

from molbench.capabilities.base import CapContext
from molbench.core.chem.fingerprint import sample_indices
from molbench.core.chem.parse import parse_dataset
from molbench.core.errors import ErrorCode, MBError
from molbench.core.stats.significance import (
    compare_values,
    normalize,
    significance_matrix,
)
from molbench.core.types import CapabilitySpec

THRESHOLD = 0.2


class RunsReq(BaseModel):
    run_ids: list[int] = Field(min_length=1)


class FairnessOut(BaseModel):
    comparable: bool
    warnings: list[str]
    sizes: dict[int, int]
    ratio: float


class AlignReq(RunsReq):
    project_id: int
    seed: int = 42


class AlignOut(BaseModel):
    n_target: int
    dataset_ids: dict[int, int]
    message: str


class DeltaReq(BaseModel):
    run_a: int
    run_b: int
    metric: str


class DeltaOut(BaseModel):
    delta: float | None
    verdict: str
    ci_low: float | None = None
    ci_high: float | None = None


class MatrixReq(RunsReq):
    metrics: list[str] = Field(default_factory=list)


class MatrixOut(BaseModel):
    matrix: dict[str, dict[str, str]]
    metrics: list[str]


class NormalizeOut(BaseModel):
    raw: dict[str, dict[str, float | None]]
    norm: dict[str, dict[str, float]]


class ConclusionOut(BaseModel):
    text: str


def _metrics(ctx: CapContext, run_id: int) -> dict:
    return ctx.store.get_metrics(run_id)


def _values(ctx: CapContext, run_ids: list[int], metrics: list[str]):
    values: dict[int, dict[str, float | None]] = {}
    cis: dict[int, dict[str, tuple[float, float] | None]] = {}
    for rid in run_ids:
        rows = _metrics(ctx, rid)
        values[rid] = {}
        cis[rid] = {}
        for key in metrics:
            row = rows.get(key)
            values[rid][key] = None if row is None else getattr(row, "value", None)
            lo = None if row is None else getattr(row, "ci_low", None)
            hi = None if row is None else getattr(row, "ci_high", None)
            cis[rid][key] = (lo, hi) if lo is not None and hi is not None else None
    return values, cis


class CheckComparable:
    SPEC = CapabilitySpec(
        id="CAP-CMP-01", name="可比性检查", version="1.0.0",
        input_model=RunsReq, output_model=FairnessOut,
        side_effects="none", idempotent=True, test_ids=("TC-CMP-01-A",),
    )

    def run(self, req: RunsReq, ctx: CapContext) -> FairnessOut:
        sizes: dict[int, int] = {}
        warnings: list[str] = []
        for rid in req.run_ids:
            run = ctx.store.get_run(rid)
            if run is None:
                raise MBError(ErrorCode.INVALID_INPUT, f"批次不存在：{rid}")
            row = ctx.store.get_dataset(int(run.dataset_id))
            sizes[rid] = int(row.n_valid) if row is not None else 0
        big = max(sizes.values()) if sizes else 0
        small = min(sizes.values()) if sizes else 0
        ratio = 1.0 - (small / big) if big else 0.0
        if ratio > THRESHOLD:
            warnings.append(
                f"样本量差异 {ratio:.0%} 超过 {THRESHOLD:.0%}，建议等量抽样后再比较"
            )
        if len(req.run_ids) > 6:
            warnings.append("一次对比超过 6 个模型，显著性矩阵可读性下降")
        return FairnessOut(
            comparable=not warnings, warnings=warnings, sizes=sizes, ratio=round(ratio, 4)
        )


class AlignSamples:
    SPEC = CapabilitySpec(
        id="CAP-CMP-02", name="等量抽样", version="1.0.0",
        input_model=AlignReq, output_model=AlignOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND), str(ErrorCode.IO_NOT_WRITABLE)),
        side_effects="db", idempotent=False, test_ids=("TC-CMP-02-A",),
    )

    def run(self, req: AlignReq, ctx: CapContext) -> AlignOut:
        plans: list[tuple[int, Path, list[str], str, int]] = []
        sizes: list[int] = []
        for rid in req.run_ids:
            run = ctx.store.get_run(rid)
            if run is None:
                raise MBError(ErrorCode.INVALID_INPUT, f"批次不存在：{rid}")
            ds = ctx.store.get_dataset(int(run.dataset_id))
            if ds is None:
                raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{run.dataset_id}")
            report = parse_dataset(Path(ds.path))
            smiles = [r.smiles for r in report.records if r.ok and r.smiles]
            sizes.append(len(smiles))
            plans.append((rid, Path(ds.path), smiles, str(ds.label), int(ds.project_id)))

        n_target = min(sizes) if sizes else 0
        if n_target == 0:
            raise MBError(ErrorCode.INVALID_INPUT, "没有可比对的有效分子")

        out_dir = Path(ctx.settings.home) / "datasets"
        out_dir.mkdir(parents=True, exist_ok=True)
        mapping: dict[int, int] = {}
        from molbench.capabilities.imp import RegisterDataset, RegisterReq

        register = RegisterDataset()
        for rid, _path, smiles, label, project_id in plans:
            idx = sample_indices(len(smiles), n_target, req.seed)
            picked = [smiles[i] for i in idx]
            target = out_dir / f"{label}_aligned_{rid}.csv"
            with target.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["smiles"])
                for smi in picked:
                    writer.writerow([smi])
            result = register.run(
                RegisterReq(path=str(target), project_id=project_id,
                            role="generated", label=f"{label}_aligned"),
                ctx,
            )
            mapping[rid] = int(result.dataset_id)
        return AlignOut(
            n_target=n_target, dataset_ids=mapping,
            message=f"已按 {n_target} 个分子对齐，请对新数据集重新计算指标",
        )


class MetricDelta:
    SPEC = CapabilitySpec(
        id="CAP-CMP-03", name="差值显著性", version="1.0.0",
        input_model=DeltaReq, output_model=DeltaOut,
        side_effects="none", idempotent=True, test_ids=("TC-CMP-03-A",),
    )

    def run(self, req: DeltaReq, ctx: CapContext) -> DeltaOut:
        values, cis = _values(ctx, [req.run_a, req.run_b], [req.metric])
        direction = ctx.metrics.spec(req.metric).direction
        result = compare_values(
            req.metric, req.run_a, req.run_b,
            values[req.run_a][req.metric], cis[req.run_a][req.metric],
            values[req.run_b][req.metric], cis[req.run_b][req.metric],
            direction=direction,
        )
        if result is None:
            return DeltaOut(delta=None, verdict="—")
        return DeltaOut(
            delta=round(result.delta, 6), verdict=result.verdict,
            ci_low=round(result.lo, 6), ci_high=round(result.hi, 6),
        )


class SignificanceMatrix:
    SPEC = CapabilitySpec(
        id="CAP-CMP-04", name="显著性矩阵", version="1.0.0",
        input_model=MatrixReq, output_model=MatrixOut,
        side_effects="none", idempotent=True, test_ids=("TC-CMP-04-A",),
    )

    def run(self, req: MatrixReq, ctx: CapContext) -> MatrixOut:
        metrics = req.metrics or [s.key for s in ctx.metrics.specs() if s.default_on]
        values, cis = _values(ctx, req.run_ids, metrics)
        directions = {m: ctx.metrics.spec(m).direction for m in metrics}
        raw = significance_matrix(values, cis, req.run_ids, metrics, directions)
        out: dict[str, dict[str, str]] = {}
        for metric, pairs in raw.items():
            out[metric] = {f"{a}-{b}": v for (a, b), v in pairs.items()}
        return MatrixOut(matrix=out, metrics=metrics)


class NormalizedMatrix:
    SPEC = CapabilitySpec(
        id="CAP-CMP-05", name="归一化指标矩阵", version="1.0.0",
        input_model=MatrixReq, output_model=NormalizeOut,
        side_effects="none", idempotent=True, test_ids=("TC-CMP-05-A",),
    )

    def run(self, req: MatrixReq, ctx: CapContext) -> NormalizeOut:
        metrics = req.metrics or [s.key for s in ctx.metrics.specs() if s.default_on]
        values, _cis = _values(ctx, req.run_ids, metrics)
        raw: dict[str, dict[str, float | None]] = {}
        norm: dict[str, dict[str, float]] = {}
        for metric in metrics:
            column = {rid: values[rid][metric] for rid in req.run_ids}
            raw[metric] = {str(k): v for k, v in column.items()}
            normed = normalize(column, ctx.metrics.spec(metric).direction)
            norm[metric] = {str(k): round(v, 4) for k, v in normed.items()}
        return NormalizeOut(raw=raw, norm=norm)


class Conclusion:
    SPEC = CapabilitySpec(
        id="CAP-CMP-06", name="生成结论", version="1.0.0",
        input_model=MatrixReq, output_model=ConclusionOut,
        side_effects="db", idempotent=True, test_ids=("TC-CMP-06-A",),
    )

    def run(self, req: MatrixReq, ctx: CapContext) -> ConclusionOut:
        metrics = req.metrics or ["validity", "uniqueness", "novelty"]
        values, _cis = _values(ctx, req.run_ids, metrics)
        labels = {}
        for rid in req.run_ids:
            run = ctx.store.get_run(rid)
            labels[rid] = str(run.model_label) if run else f"run-{rid}"
        lines: list[str] = []
        for metric in metrics:
            column = {rid: values[rid][metric] for rid in req.run_ids
                      if values[rid][metric] is not None}
            if not column:
                continue
            best = max(column, key=lambda k: column[k])
            worst = min(column, key=lambda k: column[k])
            span = abs(column[best] - column[worst])
            tag = "领先" if span > 1e-6 else "持平"
            lines.append(
                f"{metric}: {labels[best]} 最高（{column[best]:.3f}），"
                f"{labels[worst]} 最低（{column[worst]:.3f}），{tag}幅度 {span:.3f}。"
            )
        if not lines:
            lines.append("当前批次没有可比较的指标值，请先计算指标。")
        text = "本次对比共 " + str(len(req.run_ids)) + " 个模型。" + " ".join(lines)
        if len(req.run_ids) > 2:
            text += " 多组两两比较未做多重比较校正，显著性仅供参考。"
        return ConclusionOut(text=text)
